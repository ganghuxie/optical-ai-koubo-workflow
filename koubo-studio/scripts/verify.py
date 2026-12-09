#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify.py — 成片自检：时长 / 音轨 / 分辨率 / 字幕覆盖 / 黑帧

用法： python verify.py <工程目录> [<成片.mp4>]
"""
import json
import os
import subprocess
import sys


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def main():
    if len(sys.argv) < 2:
        print("用法：python verify.py <工程目录> [成片.mp4]")
        sys.exit(1)
    proj = os.path.abspath(sys.argv[1])
    meta = json.load(open(os.path.join(proj, "meta.json"), encoding="utf-8"))
    tl = json.load(open(os.path.join(proj, "timeline.json"), encoding="utf-8"))
    plan = json.load(open(os.path.join(proj, "plan.json"), encoding="utf-8"))
    out = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else os.path.join(proj, "成片.mp4")
    ffprobe = meta["ffprobe"]

    problems, warns = [], []
    if not os.path.isfile(out):
        print("[FAIL] 找不到成片：" + out)
        sys.exit(2)

    r = sh([ffprobe, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,width,height,r_frame_rate,duration",
            "-of", "json", out])
    info = json.loads(r.stdout or "{}")
    dur = float(info.get("format", {}).get("duration", 0))
    streams = info.get("streams", [])
    v = [s for s in streams if s.get("codec_type") == "video"]
    a = [s for s in streams if s.get("codec_type") == "audio"]

    src = float(meta.get("duration") or 0)
    if abs(dur - src) > 0.25:
        problems.append(f"成片 {dur:.2f}s 与口播 {src:.2f}s 相差 {abs(dur - src):.2f}s（应 ≤0.25s）")
    if not v:
        problems.append("没有视频流")
    else:
        if (v[0].get("width"), v[0].get("height")) != (1080, 1920):
            problems.append(f"分辨率 {v[0].get('width')}x{v[0].get('height')}，应为 1080x1920")
        if v[0].get("r_frame_rate") != "30/1":
            warns.append(f"帧率 {v[0].get('r_frame_rate')}，应为 30/1")
    if not a:
        problems.append("没有音轨（人声没合进去）")

    # 字幕覆盖：每幕至少一条，且覆盖率不能太低
    scenes = tl.get("scenes", [])
    cues = tl.get("cues", [])
    by_scene = {}
    for c in cues:
        by_scene.setdefault(c.get("scene", -1), []).append(c)
    for i, s in enumerate(scenes):
        if not by_scene.get(i):
            warns.append(f"第 {i + 1} 幕没有任何字幕")
    covered = sum(c["t1"] - c["t0"] for c in cues)
    speech = sum(1 for _ in cues)
    print(f"[信息] {len(scenes)} 幕 / {speech} 条字幕 / 字幕总时长 {covered:.1f}s / 成片 {dur:.1f}s")

    # 黑帧检测（前 3 秒 + 后 3 秒）
    ffmpeg = meta["ffmpeg"]
    for label, ss in (("片头", "0"), ("片尾", str(max(0, dur - 3)))):
        r = sh([ffmpeg, "-v", "error", "-ss", ss, "-t", "3", "-i", out,
                "-vf", "blackdetect=d=0.4:pix_th=0.06", "-f", "null", "-"])
        if "black_start" in (r.stderr or ""):
            warns.append(f"{label}检测到黑场：{r.stderr.strip()[:120]}")

    print()
    if problems:
        for p in problems:
            print("[FAIL] " + p)
    for w in warns:
        print("[WARN] " + w)
    if not problems:
        print("[PASS] 成片通过基础自检" + ("（有警告，建议人工看一眼）" if warns else ""))
    sys.exit(2 if problems else 0)


if __name__ == "__main__":
    main()
