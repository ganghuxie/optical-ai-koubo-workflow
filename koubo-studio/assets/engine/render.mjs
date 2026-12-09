// render.mjs — 口播成片工坊 · 出片编排器
// 动效幕：HTML 逐帧渲染 → ffmpeg 编码（可选叠圆形口播窗）
// 口播幕 / B-roll 幕：ffmpeg 基片 + 透明字幕 PNG 叠加（字幕与动效幕同一套 CSS，视觉完全一致）
// 用法：
//   node render.mjs --project <工程目录> [--out 成片.mp4]
//   node render.mjs --project <工程目录> --stills 1.5,12,40
import { openPage, waitReady, shot, shotPNG } from './cdp.mjs';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ENGINE = HERE;   // render.mjs 与 index.html / overlay.html 同目录
const W = 1080, H = 1920;

const argv = process.argv.slice(2);
const arg = (k, d) => { const i = argv.indexOf('--' + k); return i >= 0 ? argv[i + 1] : d; };
const has = k => argv.includes('--' + k);

const PROJ = path.resolve(arg('project', '.'));
const say = (...a) => console.log(...a);

function readJSON(p, fallback) {
  if (!fs.existsSync(p)) {
    if (fallback !== undefined) return fallback;
    throw new Error('缺少文件: ' + p);
  }
  return JSON.parse(fs.readFileSync(p, 'utf8'));
}

const plan = readJSON(path.join(PROJ, 'plan.json'));
const timeline = readJSON(path.join(PROJ, 'timeline.json'));
const meta = readJSON(path.join(PROJ, 'meta.json'));

const FFMPEG = meta.ffmpeg;
if (!FFMPEG || !fs.existsSync(FFMPEG)) throw new Error('meta.json 里的 ffmpeg 路径无效: ' + FFMPEG);
const FPS = plan.fps || meta.fps || 30;
const OUT = path.resolve(PROJ, arg('out', '成片.mp4'));
const CACHE = path.join(PROJ, '.cache');
fs.mkdirSync(CACHE, { recursive: true });

// ---------- 合并 plan 与 timeline ----------
const scenes = timeline.scenes.map((s, i) => Object.assign({}, plan.scenes[i] || {}, s, { index: i }));
scenes.forEach(s => { s.template = s.template || 'hero'; });

// 帧量化，保证帧数累加严格等于全片
let acc = 0;
for (const s of scenes) {
  s.f0 = acc;
  s.f1 = Math.round(s.t1 * FPS);
  if (s.f1 <= s.f0) s.f1 = s.f0 + 1;
  s.frames = s.f1 - s.f0;
  s.t0 = s.f0 / FPS;
  s.t1 = s.f1 / FPS;
  acc = s.f1;
}
const TOTAL_FRAMES = acc;
const TOTAL_SEC = TOTAL_FRAMES / FPS;
say(`[plan] ${scenes.length} 幕 / ${TOTAL_FRAMES} 帧 / ${TOTAL_SEC.toFixed(2)}s`);

// 字幕按幕分配（用 scene 下标，避免幕边界微调时丢字幕）
const allCues = timeline.cues || [];
for (const s of scenes) {
  s.cues = allCues.filter(c => c.scene === s.index);
}
// 兼容没有 scene 字段的旧 timeline
if (allCues.length && allCues[0].scene === undefined) {
  for (const s of scenes) s.cues = allCues.filter(c => c.t0 >= s.t0 - 0.001 && c.t0 < s.t1);
}

// ---------- 公共 ffmpeg ----------
function ff(args, { label = '' } = {}) {
  return new Promise((resolve, reject) => {
    const p = spawn(FFMPEG, args, { stdio: ['ignore', 'ignore', 'pipe'], windowsHide: true });
    let err = '';
    p.stderr.on('data', d => { err += d.toString(); if (err.length > 8000) err = err.slice(-4000); });
    p.on('close', c => c === 0 ? resolve() : reject(new Error(`${label || 'ffmpeg'} 退出码 ${c}\n${err.slice(-1500)}`)));
    p.on('error', reject);
  });
}

async function ffWithPipe(args, framesFn, label) {
  const p = spawn(FFMPEG, args, { stdio: ['pipe', 'ignore', 'pipe'], windowsHide: true });
  let err = '';
  p.stderr.on('data', d => { err += d.toString(); if (err.length > 8000) err = err.slice(-4000); });
  p.stdin.on('error', () => { });   // ffmpeg 早退时避免 EPIPE 崩进程
  const done = new Promise((res, rej) => p.on('close', c => c === 0 ? res() : rej(new Error(`${label} 退出码 ${c}\n${err.slice(-1500)}`))));
  await framesFn(async buf => {
    if (!p.stdin.write(buf)) await new Promise(r => p.stdin.once('drain', r));
  });
  p.stdin.end();
  await done;
}

// 圆形口播窗素材（掩膜 + 白圈）
const CAM = meta.cam || { size: 356, x: 785, y: 1440 };
const MASK = path.join(CACHE, 'cam_mask.png');
const RING = path.join(CACHE, 'cam_ring.png');
async function ensureCamAssets() {
  const r = CAM.size / 2;
  if (!fs.existsSync(MASK)) {
    await ff(['-y', '-loglevel', 'error', '-f', 'lavfi', '-i', `color=c=black:s=${CAM.size}x${CAM.size}:d=1`,
      '-vf', `geq=lum='if(lte(hypot(X-${r + 0.5},Y-${r + 0.5}),${r}),255,0)':cb=128:cr=128`,
      '-frames:v', '1', MASK], { label: '掩膜' });
  }
  if (!fs.existsSync(RING)) {
    await ff(['-y', '-loglevel', 'error', '-f', 'lavfi', '-i', `color=c=black:s=${CAM.size}x${CAM.size}:d=1`,
      '-vf', `format=rgba,geq=r=255:g=255:b=255:a='if(between(hypot(X-${r + 0.5},Y-${r + 0.5}),${r - 7},${r}),255,0)'`,
      '-frames:v', '1', RING], { label: '白圈' });
  }
}

// ---------- ok / 静帧模式 ----------
const STILLS = arg('stills', null);
const motionScenes = scenes.filter(s => (s.type || 'motion') === 'motion');

const page = await openPage({ url: 'file:///' + path.join(ENGINE, 'index.html').replace(/\\/g, '/'), width: W, height: H });
await waitReady(page.cdp);
await page.cdp.eval(`window.init(${JSON.stringify({
  subLow: false,
  scenes: scenes.map(s => ({
    t0: s.t0, t1: s.t1, type: s.type, template: s.template, pill: s.pill,
    title: s.title, sub: s.sub, fields: s.fields
  })),
  cues: allCues.map(c => ({ t0: c.t0, t1: c.t1, zh: c.zh }))
})});`);

const overlayPage = await openPage({
  url: 'file:///' + path.join(ENGINE, 'overlay.html').replace(/\\/g, '/'),
  width: W, height: H, transparent: true
});
await waitReady(overlayPage.cdp);

if (STILLS) {
  const dir = path.join(PROJ, '_stills');
  fs.mkdirSync(dir, { recursive: true });
  for (const t of STILLS.split(',').map(Number)) {
    const p = path.join(dir, 't' + String(t).replace('.', '_') + '.jpg');
    const sc = scenes.find(s => t >= s.t0 && t < s.t1) || scenes[scenes.length - 1];
    if ((sc.type || 'motion') === 'motion') {
      await page.cdp.eval(`window.renderAt(${t})`);
      fs.writeFileSync(p, await shot(page.cdp));
    } else {
      // B-roll / 口播幕：ffmpeg 取基帧 + 叠透明字幕，还原真实成片效果
      const isB = sc.type === 'broll';
      const cue = sc.cues.find(c => t >= c.t0 && t < c.t1);
      await overlayPage.cdp.eval(`window.showOverlay(${JSON.stringify({
        lines: cue ? String(cue.zh).split('\n') : [],
        y: isB ? 1560 : 1150, mark: sc.mark || ''
      })})`);
      const ovP = path.join(CACHE, 'still_ov.png');
      fs.writeFileSync(ovP, await shotPNG(overlayPage.cdp));
      const src = isB ? path.resolve(PROJ, sc.clip) : meta.talk;
      const ss = isB ? String(Math.max(0, (t - sc.t0) % 5)) : String(t);
      const args = ['-y', '-loglevel', 'error', '-ss', ss];
      if (isB) args.unshift('-stream_loop', '-1');
      args.push('-i', src, '-loop', '1', '-framerate', '30', '-i', ovP,
        '-filter_complex', `[0:v]scale=${W}:${H}:force_original_aspect_ratio=increase,crop=${W}:${H},setsar=1[b];[b][1:v]overlay=0:0[v]`,
        '-map', '[v]', '-frames:v', '1', p);
      await ff(args, { label: '静帧合成' });
    }
    say('静帧', t, '→', p);
  }
  page.close();
  overlayPage.close();
  process.exit(0);
}

// ---------- 渲染 ----------
const segFiles = [];
const t0 = Date.now();

async function renderMotionScene(s) {
  const out = path.join(CACHE, `seg_${String(s.index).padStart(2, '0')}.mp4`);
  const useCam = !!(meta.cam && meta.cam.enabled) && !!s.showCam;
  const args = [
    '-y', '-loglevel', 'error',
    '-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', String(FPS), '-i', '-'
  ];
  const filter = [];

  if (useCam) {
    args.push('-ss', String(s.t0), '-t', String(s.t1 - s.t0), '-i', meta.talk);
    args.push('-loop', '1', '-framerate', String(FPS), '-i', MASK);
    args.push('-loop', '1', '-framerate', String(FPS), '-i', RING);
    const cx = Math.round(CAM.x - CAM.size / 2);
    const cy = Math.round(CAM.y - CAM.size / 2);
    filter.push(`[1:v]scale=${CAM.size}:${CAM.size}:force_original_aspect_ratio=increase,crop=${CAM.size}:${CAM.size},setsar=1[cam]`);
    filter.push(`[2:v]format=gray[mask]`);
    filter.push(`[cam][mask]alphamerge[camm]`);
    filter.push(`[0:v][camm]overlay=${cx}:${cy}[ov1]`);
    filter.push(`[ov1][3:v]overlay=${cx}:${cy}[vout]`);
  } else {
    filter.push(`[0:v]null[vout]`);
  }

  args.push('-filter_complex', filter.join(';'), '-map', '[vout]',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p',
    '-r', String(FPS), '-frames:v', String(s.frames), '-an', out);

  await ffWithPipe(args, async write => {
    for (let f = s.f0; f < s.f1; f++) {
      await page.cdp.eval(`window.renderAt(${f / FPS})`);
      await write(await shot(page.cdp));
      if ((f - s.f0) % 90 === 0 && f > s.f0) {
        process.stdout.write(`  幕${s.index + 1} ${f - s.f0}/${s.frames} 帧 ${((Date.now() - t0) / 1000).toFixed(0)}s\n`);
      }
    }
  }, '动效幕' + (s.index + 1));

  segFiles[s.index] = out;
  say(`[动效] 幕${s.index + 1} ${s.template} ${s.frames}帧 → ${path.basename(out)}`);
}

async function renderVideoScene(s) {
  const out = path.join(CACHE, `seg_${String(s.index).padStart(2, '0')}.mp4`);
  const dur = s.t1 - s.t0;
  const isBroll = s.type === 'broll';
  const src = isBroll ? path.resolve(PROJ, s.clip) : meta.talk;
  if (!fs.existsSync(src)) throw new Error('找不到素材: ' + src);

  // 1) 字幕/角标 PNG（每个 cue 一张，透明底，与动效幕同一套样式）
  const pngs = [];
  const y = isBroll ? 1560 : 1150;
  for (let i = 0; i < s.cues.length; i++) {
    const c = s.cues[i];
    await overlayPage.cdp.eval(`window.showOverlay(${JSON.stringify({ lines: String(c.zh).split('\n'), y, mark: s.mark || '' })})`);
    const p = path.join(CACHE, `ov_${s.index}_${i}.png`);
    fs.writeFileSync(p, await shotPNG(overlayPage.cdp));
    pngs.push({ p, a: Math.max(0, c.t0 - s.t0), b: Math.min(dur, c.t1 - s.t0) });
  }

  // 2) 拼 ffmpeg
  const args = ['-y', '-loglevel', 'error'];
  if (isBroll) args.push('-stream_loop', '-1');
  if (!isBroll) args.push('-ss', String(s.t0));
  args.push('-i', src);
  for (const o of pngs) args.push('-loop', '1', '-framerate', String(FPS), '-i', o.p);

  const f = [];
  f.push(`[0:v]scale=${W}:${H}:force_original_aspect_ratio=increase,crop=${W}:${H},setsar=1,fps=${FPS}[base]`);
  let last = 'base';
  pngs.forEach((o, i) => {
    const tag = 'v' + (i + 1);
    f.push(`[${last}][${i + 1}:v]overlay=0:0:enable='between(t,${o.a.toFixed(3)},${o.b.toFixed(3)})'[${tag}]`);
    last = tag;
  });
  f.push(`[${last}]null[vout]`);

  args.push('-filter_complex', f.join(';'), '-map', '[vout]',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p',
    '-r', String(FPS), '-frames:v', String(s.frames), '-an', out);

  await ff(args, { label: (isBroll ? 'B-roll' : '口播') + '幕' + (s.index + 1) });
  segFiles[s.index] = out;
  say(`[${isBroll ? 'B-roll' : '口播'}] 幕${s.index + 1} ${s.frames}帧 ${s.cues.length}条字幕 → ${path.basename(out)}`);
}

if (meta.cam && meta.cam.enabled && motionScenes.some(s => s.showCam)) await ensureCamAssets();

for (const s of scenes) {
  if ((s.type || 'motion') === 'motion') await renderMotionScene(s);
  else await renderVideoScene(s);
}
page.close();
overlayPage.close();

// ---------- 拼接 + 合音 ----------
const listFile = path.join(CACHE, 'concat.txt');
fs.writeFileSync(listFile, segFiles.map(p => `file '${p.replace(/\\/g, '/').replace(/'/g, "'\\''")}'`).join('\n'));

const silent = path.join(CACHE, 'video_silent.mp4');
say('[拼] concat ' + segFiles.length + ' 段');
try {
  await ff(['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', listFile, '-c', 'copy', silent], { label: 'concat' });
} catch (e) {
  say('[拼] 直接拷贝失败，改用重编码');
  await ff(['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', listFile,
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', String(FPS), '-an', silent], { label: 'concat-re' });
}

say('[音] 合入人声');
await ff(['-y', '-loglevel', 'error', '-i', silent, '-i', meta.voice,
  '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', OUT], { label: 'mux' });

// 落统计
fs.writeFileSync(path.join(PROJ, 'render.json'), JSON.stringify({
  out: OUT, fps: FPS, frames: TOTAL_FRAMES, seconds: TOTAL_SEC,
  scenes: scenes.length, segments: segFiles.length,
  elapsedSec: Math.round((Date.now() - t0) / 1000)
}, null, 2));
say(`完成 → ${OUT}（${TOTAL_SEC.toFixed(1)}s，耗时 ${((Date.now() - t0) / 1000 / 60).toFixed(1)} 分钟）`);
