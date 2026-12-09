#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""new_project.py — 建一个口播成片工程骨架

用法： python new_project.py <工程目录>
"""
import json
import os
import sys


def main():
    if len(sys.argv) < 2:
        print("用法：python new_project.py <工程目录>")
        sys.exit(1)
    proj = os.path.abspath(sys.argv[1])
    for d in (proj, os.path.join(proj, "broll")):
        os.makedirs(d, exist_ok=True)

    script = os.path.join(proj, "script.md")
    if not os.path.exists(script):
        open(script, "w", encoding="utf-8").write(
            "# 口播逐字稿\n"
            "# 一行一句，与录音一字不差（这是字幕对时的唯一依据，不要改写）\n\n"
            "第一句口播原文。\n"
            "第二句口播原文。\n")

    plan = os.path.join(proj, "plan.json")
    if not os.path.exists(plan):
        demo = {
            "fps": 30,
            "scenes": [
                {"type": "motion", "template": "hero", "showCam": True,
                 "pill": "栏目名",
                 "title": ["第一行标题", "第二行标题"],
                 "sub": "一句话副标", "text": "第一句口播原文。"},
                {"type": "motion", "template": "list", "showCam": True,
                 "pill": "要点",
                 "title": ["三个要点", "一次说清"],
                 "fields": {"items": [
                     {"t": "要点一", "d": "一句话解释"},
                     {"t": "要点二", "d": "一句话解释"},
                     {"t": "要点三", "d": "一句话解释"}]},
                 "text": "第二句口播原文。"}
            ]
        }
        json.dump(demo, open(plan, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    print("[ok] 工程目录：" + proj)
    print("     请放入：")
    print("       talk.mp4    口播/数字人视频")
    print("       broll/      空镜头（可选，01_xxx.mp4）")
    print("     然后改 script.md（逐字稿）与 plan.json（幕规划）")
    print("     下一步：python scripts/prepare.py \"%s\"" % proj)


if __name__ == "__main__":
    main()
