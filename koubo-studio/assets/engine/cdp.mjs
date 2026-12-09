// cdp.mjs — 零依赖 CDP 渲染器
// 用 Node 22 自带的 WebSocket + fetch 驱动 Edge/Chrome 无头，逐帧截图。
// 不依赖 puppeteer / playwright，装完技能即可跑。
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const sleep = ms => new Promise(r => setTimeout(r, ms));

export const BROWSER_CANDIDATES = [
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  process.env.LOCALAPPDATA ? path.join(process.env.LOCALAPPDATA, 'Google/Chrome/Application/chrome.exe') : '',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
].filter(Boolean);

export function findBrowser() {
  if (process.env.BROWSER_EXE && fs.existsSync(process.env.BROWSER_EXE)) return process.env.BROWSER_EXE;
  for (const p of BROWSER_CANDIDATES) if (fs.existsSync(p)) return p;
  throw new Error('未找到 Edge / Chrome。请设置环境变量 BROWSER_EXE 指向浏览器可执行文件。');
}

class CDP {
  constructor(ws) {
    this.ws = ws; this.id = 0; this.waiters = new Map(); this.listeners = new Map();
  }
  static async connect(url) {
    const ws = new WebSocket(url);
    const self = Object.create(CDP.prototype);
    self.ws = ws; self.id = 0; self.waiters = new Map(); self.listeners = new Map();
    ws.addEventListener('message', ev => {
      const msg = JSON.parse(ev.data);
      if (msg.id && self.waiters.has(msg.id)) {
        const { res, rej } = self.waiters.get(msg.id);
        self.waiters.delete(msg.id);
        msg.error ? rej(new Error(msg.error.message)) : res(msg.result);
      } else if (msg.method) {
        (self.listeners.get(msg.method) || []).forEach(f => f(msg.params));
      }
    });
    await new Promise((res, rej) => {
      ws.addEventListener('open', res, { once: true });
      ws.addEventListener('error', () => rej(new Error('CDP 连接失败')), { once: true });
    });
    return self;
  }
  on(method, fn) {
    if (!this.listeners.has(method)) this.listeners.set(method, []);
    this.listeners.get(method).push(fn);
  }
  once(method, timeout = 90000) {
    return new Promise((res, rej) => {
      const t = setTimeout(() => rej(new Error('等待 ' + method + ' 超时')), timeout);
      this.on(method, p => { clearTimeout(t); res(p); });
    });
  }
  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((res, rej) => {
      this.waiters.set(id, { res, rej });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async eval(expression, awaitPromise = false) {
    const r = await this.send('Runtime.evaluate', { expression, awaitPromise, returnByValue: true });
    if (r.exceptionDetails) {
      const d = r.exceptionDetails.exception?.description || r.exceptionDetails.text;
      throw new Error('页面 JS 报错 → ' + d);
    }
    return r.result.value;
  }
}

export async function openPage({ url, width = 1080, height = 1920, timeout = 90000, transparent = false }) {
  const exe = findBrowser();
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'koubo-prof-'));
  const proc = spawn(exe, [
    '--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + profile,
    '--allow-file-access-from-files', '--hide-scrollbars', '--mute-audio',
    '--autoplay-policy=no-user-gesture-required',
    '--force-device-scale-factor=1', '--font-render-hinting=none', '--disable-lcd-text',
    '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-features=CalculateNativeWinOcclusion,Translate',
    '--run-all-compositor-stages-before-draw',
    `--window-size=${width},${height}`,
    'about:blank'
  ], { stdio: 'ignore', windowsHide: true });

  const portFile = path.join(profile, 'DevToolsActivePort');
  let port = null;
  for (let i = 0; i < 300 && !port; i++) {
    if (fs.existsSync(portFile)) {
      const first = fs.readFileSync(portFile, 'utf8').split('\n')[0];
      if (first && first.trim()) port = first.trim();
    }
    if (!port) await sleep(100);
  }
  if (!port) { proc.kill(); throw new Error('浏览器未能启动调试端口'); }

  let target = null;
  for (let i = 0; i < 120 && !target; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      target = list.find(t => t.type === 'page');
    } catch (e) { /* 端口还没起来 */ }
    if (!target) await sleep(100);
  }
  if (!target) { proc.kill(); throw new Error('未找到可用的页面 target'); }

  const cdp = await CDP.connect(target.webSocketDebuggerUrl);
  await cdp.send('Page.enable');
  await cdp.send('Runtime.enable');
  await cdp.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
  if (transparent) {
    await cdp.send('Emulation.setDefaultBackgroundColorOverride', { color: { r: 0, g: 0, b: 0, a: 0 } });
  }

  const loaded = cdp.once('Page.loadEventFired', timeout);
  await cdp.send('Page.navigate', { url });
  await loaded;
  await sleep(120);

  return {
    cdp,
    close() { try { cdp.ws.close(); } catch (e) { } try { proc.kill(); } catch (e) { } }
  };
}

export async function waitReady(cdp, timeout = 60000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeout) {
    if (await cdp.eval('window.__ready === true').catch(() => false)) return;
    await sleep(80);
  }
  throw new Error('页面 60s 内仍未就绪（window.__ready 未置 true）');
}

export async function shot(cdp) {
  const r = await cdp.send('Page.captureScreenshot', {
    format: 'jpeg', quality: 95, optimizeForSpeed: true, captureBeyondViewport: false
  });
  return Buffer.from(r.data, 'base64');
}

export async function shotPNG(cdp) {
  const r = await cdp.send('Page.captureScreenshot', {
    format: 'png', optimizeForSpeed: true, captureBeyondViewport: false
  });
  return Buffer.from(r.data, 'base64');
}
