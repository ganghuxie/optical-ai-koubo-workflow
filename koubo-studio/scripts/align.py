#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""align.py — 把脚本文字对齐到真实人声

思路：不依赖 ASR。用能量谷检测出所有「在说话」的片段，再按字数把每一幕
分配给它应占的语音片段（动态规划求最小误差），幕内按字宽比例分时。
好处：文字 100% 来自你的脚本，不会有语音识别错字/数字漂移；纯离线，无模型依赖。

用法： python align.py <工程目录>
输入： <工程>/meta.json  <工程>/plan.json  <工程>/voice.wav
输出： <工程>/timeline.json
"""
import json
import os
import sys
import wave
import math
import array

PUNCT = "，。！？；：、,.!?;:…—"
PAUSE_MIN = 0.22      # 小于这个间隔视为同一句
SPEECH_MIN = 0.12     # 短于这个的噪音段丢弃
CUE_MAX = 13          # 单条字幕最大字数


def die(m):
    print("[错误] " + m)
    sys.exit(1)


def read_wav(path):
    with wave.open(path, "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            die("voice.wav 必须是 16bit 单声道，请重跑 prepare.py")
        sr = w.getframerate()
        n = w.getnframes()
        raw = w.readframes(n)
    return sr, raw


def rms_series(raw, sr, hop=0.02):
    step = max(1, int(sr * hop))
    total = len(raw) // 2
    out = []
    for i in range(0, total - step, step):
        a = array.array("h")
        a.frombytes(raw[i * 2:(i + step) * 2])
        s = 0
        for v in a:
            s += v * v
        out.append(math.sqrt(s / len(a)))
    return out, hop


def detect_runs(rms, hop):
    if not rms:
        return []
    srt = sorted(rms)
    noise = srt[int(len(srt) * 0.10)]
    peak = srt[int(len(srt) * 0.95)]
    thr = max(noise * 3.2, peak * 0.10, 60.0)
    flags = [v > thr for v in rms]

    runs = []
    start = None
    for i, f in enumerate(flags):
        if f and start is None:
            start = i
        elif not f and start is not None:
            runs.append([start * hop, i * hop])
            start = None
    if start is not None:
        runs.append([start * hop, len(flags) * hop])

    merged = []
    for r in runs:
        if merged and r[0] - merged[-1][1] < PAUSE_MIN:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    return [r for r in merged if r[1] - r[0] >= SPEECH_MIN]


def char_weight(ch):
    if ch.isspace():
        return 0.12
    if ch in PUNCT:
        return 0.18
    if ord(ch) < 128:
        return 0.52
    return 1.0


def split_cues(text, maxlen=CUE_MAX):
    cues = []
    i, n = 0, len(text)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        hard = min(n, i + maxlen)
        cut = -1
        for j in range(i + 1, hard + 1):
            if text[j - 1] in PUNCT:
                cut = j
        if cut > i:
            end = cut
        else:
            end = hard
            while end < n and end > i + 2:
                a, b = text[end - 1], text[end]
                if a.isascii() and b.isascii() and not a.isspace() and not b.isspace():
                    end -= 1
                else:
                    break
            if end <= i:
                end = hard
        seg = text[i:end].strip()
        if seg:
            cues.append((i, end, seg))
        i = end

    # 纯标点的碎片并入上一条，避免出现只显示「。」的字幕
    cleaned = []
    for (a, b, seg) in cues:
        if cleaned and all(c in PUNCT or c.isspace() for c in seg):
            pa, pb, ps = cleaned[-1]
            cleaned[-1] = (pa, b, ps + seg)
        else:
            cleaned.append((a, b, seg))
    return cleaned


def char_times(text, runs):
    """把字符逐个映射到时间轴，只在语音段内推进（停顿不占字幕时间）"""
    if not runs:
        return [(0.0, 0.0)] * len(text)
    ws = [char_weight(c) for c in text]
    W = sum(ws) or 1.0
    D = sum(e - s for s, e in runs) or 1.0

    # 每个 run 分到的权重
    targets = []
    used = 0.0
    for i, (s, e) in enumerate(runs):
        if i == len(runs) - 1:
            targets.append(max(0.0, W - used))
        else:
            t = (e - s) / D * W
            targets.append(t)
            used += t

    times = []
    idx = 0
    for ri, (rs, re) in enumerate(runs):
        tg = targets[ri]
        acc = 0.0
        span = re - rs
        while idx < len(text) and acc < tg - 1e-9:
            w = ws[idx]
            t0 = rs + (acc / tg) * span if tg > 0 else rs
            acc2 = min(acc + w, tg)
            t1 = rs + (acc2 / tg) * span if tg > 0 else re
            times.append((t0, t1))
            acc += w
            idx += 1
    while idx < len(text):
        end = runs[-1][1]
        times.append((end, end))
        idx += 1
    return times


def dp_align(exp, runs):
    """已弃用：仅按时长的 DP 在语速不均时会错位，保留作参考"""
    return None


def global_map(scene_texts, runs):
    """把全片字符按字宽比例铺到所有语音段上（停顿不占时间）。
    返回 (每幕的首字符全局下标, 逐字符时间轴)。
    这么做的好处：所有幕共享同一条时间轴，边界天然无缝，不会因某一幕
    估长估短而在后面累积错位。"""
    flat = []          # [(scene_idx, char)]
    starts = []
    for si, t in enumerate(scene_texts):
        starts.append(len(flat))
        for ch in t:
            flat.append((si, ch))
    starts.append(len(flat))

    ws = [char_weight(ch) for _, ch in flat]
    W = sum(ws) or 1.0
    D = sum(e - s for s, e in runs) or 1.0

    times = [None] * len(flat)
    idx = 0
    for ri, (rs, re) in enumerate(runs):
        if idx >= len(flat):
            break
        tg = W * (re - rs) / D if ri < len(runs) - 1 else sum(ws[idx:])
        span = re - rs
        acc = 0.0
        while idx < len(flat) and acc < tg - 1e-9:
            w = ws[idx]
            t0 = rs + (acc / tg) * span if tg > 0 else rs
            acc2 = min(acc + w, tg)
            t1 = rs + (acc2 / tg) * span if tg > 0 else re
            times[idx] = (t0, t1)
            acc += w
            idx += 1
    tail = runs[-1][1]
    for i in range(len(flat)):
        if times[i] is None:
            times[i] = (tail, tail)
    return starts, times


def main():
    if len(sys.argv) < 2:
        die("用法：python align.py <工程目录>")
    proj = os.path.abspath(sys.argv[1])
    meta = json.load(open(os.path.join(proj, "meta.json"), encoding="utf-8"))
    plan = json.load(open(os.path.join(proj, "plan.json"), encoding="utf-8"))
    scenes = plan.get("scenes", [])
    if not scenes:
        die("plan.json 里没有 scenes")

    texts = []
    for i, s in enumerate(scenes):
        t = (s.get("text") or "").strip()
        if not t:
            t = "".join(s.get("title") or []) + (s.get("sub") or "")
        t = " ".join(t.split())
        if not t:
            die(f"第 {i + 1} 幕没有 text 字段，无法对齐。每幕都要写该段口播原文。")
        texts.append(t)

    total_dur = float(meta.get("duration") or 0)
    sr, raw = read_wav(meta["voice"])
    rms, hop = rms_series(raw, sr)
    audio_dur = len(rms) * hop
    total_dur = min(total_dur or audio_dur, audio_dur)

    runs = detect_runs(rms, hop)
    if not runs:
        die("没检测到人声片段，检查 voice.wav 是否静音。")
    print(f"[ai] 人声 {audio_dur:.1f}s，切出 {len(runs)} 个语音片段，{len(scenes)} 幕")

    texts_all = texts
    starts, times = global_map(texts_all, runs)

    out_scenes, out_cues = [], []
    for i, s in enumerate(scenes):
        a, b = starts[i], starts[i + 1]
        st = times[a][0] if a < len(times) else total_dur
        en = times[b][0] if b < len(times) else total_dur
        if i == 0:
            st = 0.0
        if i == len(scenes) - 1:
            en = total_dur
        out_scenes.append({"t0": round(st, 3), "t1": round(en, 3), "type": s.get("type", "motion")})

        # 先在长停顿处再切一刀，字幕断句跟着呼吸走，不跨大停顿
        pieces = []
        for (ca, cb, seg) in split_cues(texts[i]):
            gs, ge = a + ca, a + min(cb, len(texts[i]))
            cur = gs
            for k in range(gs, ge - 1):
                if times[k + 1][0] - times[k][1] > 0.45 and k + 1 - cur >= 4:
                    pieces.append((cur, k + 1))
                    cur = k + 1
            pieces.append((cur, ge))

        # 太碎的片段（<3 字）并回相邻片段，避免「？」「转。」单独上屏
        merged = []
        for p in pieces:
            if merged and (p[1] - p[0] < 3 or merged[-1][1] - merged[-1][0] < 3):
                merged[-1] = (merged[-1][0], p[1])
            else:
                merged.append(p)
        pieces = merged

        for (gs, ge) in pieces:
            zh = texts[i][gs - a:ge - a].strip()
            if not zh:
                continue
            t0 = times[gs][0]
            t1 = times[ge - 1][1]
            if t1 - t0 < 0.34:
                t1 = t0 + 0.34
            out_cues.append({"t0": round(max(0.0, t0), 3),
                             "t1": round(min(total_dur, t1), 3),
                             "zh": zh, "scene": i})

    # 幕边界吸附到最近的停顿中点：避免把一幕切在词中间
    pauses = [round((runs[i][1] + runs[i + 1][0]) / 2, 3) for i in range(len(runs) - 1)]
    for i in range(1, len(out_scenes)):
        b = out_scenes[i]["t0"]
        best, bd = None, 1.2
        for p in pauses:
            d = abs(p - b)
            if d < bd:
                best, bd = p, d
        if best is not None:
            out_scenes[i]["t0"] = best
            out_scenes[i - 1]["t1"] = best

    # 幕边界必须严丝合缝：无缝、无重叠（渲染按帧连续切，有缝会整体错位）
    out_scenes[0]["t0"] = 0.0
    out_scenes[-1]["t1"] = round(total_dur, 3)
    for i in range(1, len(out_scenes)):
        out_scenes[i]["t0"] = out_scenes[i - 1]["t1"]

    tl = {"duration": round(total_dur, 3), "scenes": out_scenes, "cues": out_cues}
    json.dump(tl, open(os.path.join(proj, "timeline.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    print(f"[ok] {len(out_scenes)} 幕 / {len(out_cues)} 条字幕 → timeline.json")
    flags = []
    for i, s in enumerate(out_scenes):
        tpl = plan["scenes"][i].get("template", "-")
        dur = s["t1"] - s["t0"]
        rate = len(texts[i]) / dur if dur > 0 else 0
        mark = ""
        if rate > 7.6 or (rate < 2.6 and len(texts[i]) > 6):
            mark = "  ← 语速异常，检查第 %d 句是否与录音一致" % (i + 1)
            flags.append(i + 1)
        print(f"     幕{i + 1:>2} {s['t0']:>7.2f}-{s['t1']:>7.2f}  {dur:>5.1f}s  "
              f"{rate:>4.1f}字/秒  {s['type']:<6} {tpl}{mark}")
    if flags:
        print(f"[warn] 第 {flags} 幕字数与时长不匹配。最常见原因：script.md 漏了某段口播，"
              f"导致后面整片错位。请核对文案与录音逐字一致。")
    over = [c for c in out_cues if len(c["zh"]) > CUE_MAX + 2]
    if over:
        print(f"[warn] {len(over)} 条字幕超过 {CUE_MAX} 字，检查是否数字/英文被切开")
    print("[next] node render.mjs --project <工程目录>")


if __name__ == "__main__":
    main()
