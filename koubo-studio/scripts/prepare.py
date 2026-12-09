#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""prepare.py — 素材归位：定位 ffmpeg、拼接口播视频、抽人声音轨、写 meta.json

用法： python prepare.py <工程目录> [--cam-off] [--cam-center X,Y]
产物： <工程>/meta.json  <工程>/voice.wav  <工程>/talk.mp4(必要时)
"""
import json
import os
import shutil
import subprocess
import sys
import glob

WIN_FFMPEG_CANDIDATES = [
    r"C:\ffmpeg\bin\ffmpeg.exe",
    r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links\ffmpeg.exe"),
    os.path.expandvars(r"%USERPROFILE%\scoop\shims\ffmpeg.exe"),
    r"D:\AI工作空间\04_内容创作\视频号下载\.tools\bin\ffmpeg.exe",
]


def die(msg):
    print("[错误] " + msg)
    sys.exit(1)


def find_ffmpeg(name="ffmpeg"):
    env = os.environ.get(("FFMPEG" if name == "ffmpeg" else "FFPROBE"), "")
    if env and os.path.isfile(env):
        return env
    p = shutil.which(name)
    if p:
        return p
    for c in WIN_FFMPEG_CANDIDATES:
        cand = c if name == "ffmpeg" else c.replace("ffmpeg.exe", "ffprobe.exe")
        if cand and os.path.isfile(cand):
            return cand
    try:
        import imageio_ffmpeg  # 可选依赖
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    die(f"未找到 {name}。请安装 ffmpeg（Windows: winget install Gyan.FFmpeg），"
        f"或设置环境变量 {('FFMPEG' if name=='ffmpeg' else 'FFPROBE')} 指向可执行文件。")


def probe(ffprobe, path):
    out = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration,size",
         "-show_entries", "stream=codec_type,width,height,duration",
         "-of", "json", path],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if out.returncode != 0:
        die(f"读取媒体信息失败：{path}\n{out.stderr[-500:]}")
    return json.loads(out.stdout or "{}")


def run(ffmpeg, args, label):
    r = subprocess.run([ffmpeg] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        die(f"{label} 失败\n{r.stderr[-800:]}")


def main():
    if len(sys.argv) < 2:
        die("用法：python prepare.py <工程目录>")
    proj = os.path.abspath(sys.argv[1])
    if not os.path.isdir(proj):
        die("工程目录不存在：" + proj)
    args = sys.argv[2:]
    cam_off = "--cam-off" in args
    cam_center = None
    if "--cam-center" in args:
        try:
            cam_center = [float(x) for x in args[args.index("--cam-center") + 1].split(",")]
        except Exception:
            die("--cam-center 格式是 X,Y，例如 0.5,0.42")

    ffmpeg = find_ffmpeg("ffmpeg")
    ffprobe = find_ffmpeg("ffprobe")

    # ---- 1. 脚本 ----
    script = None
    for n in ("script.md", "script.txt", "脚本.md", "脚本.txt"):
        p = os.path.join(proj, n)
        if os.path.isfile(p):
            script = p
            break
    if not script:
        die("工程目录里没有 script.md（口播脚本），这是必需的。")

    # ---- 2. 口播 / 数字人视频 ----
    talk_files = sorted(glob.glob(os.path.join(proj, "talk*.mp4")) +
                        glob.glob(os.path.join(proj, "talk", "*.mp4")) +
                        glob.glob(os.path.join(proj, "口播*.mp4")))
    if not talk_files:
        die("没有找到口播视频。请放 talk.mp4（或 talk/talk_01.mp4…、口播xxx.mp4）到工程目录。")
    talk_out = os.path.join(proj, "talk.mp4")
    if len(talk_files) == 1:
        if os.path.abspath(talk_files[0]) != os.path.abspath(talk_out):
            shutil.copyfile(talk_files[0], talk_out)
    else:
        lst = os.path.join(proj, ".cache")
        os.makedirs(lst, exist_ok=True)
        lp = os.path.join(lst, "talk_concat.txt")
        with open(lp, "w", encoding="utf-8") as f:
            for t in talk_files:
                f.write("file '%s'\n" % t.replace("\\", "/").replace("'", "'\\''"))
        run(ffmpeg, ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                     "-i", lp, "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                     "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", talk_out],
            "拼接多段口播视频")

    info = probe(ffprobe, talk_out)
    dur = float(info.get("format", {}).get("duration", 0))
    vs = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    if not vs:
        die("口播视频里没有视频流。")
    if dur <= 0:
        die("读不到口播视频时长。")

    # ---- 3. 人声音轨 ----
    voice = os.path.join(proj, "voice.wav")
    run(ffmpeg, ["-y", "-loglevel", "error", "-i", talk_out,
                 "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", voice],
        "抽取人声音轨")

    # ---- 4. B-roll 清单 ----
    bro = []
    bdir = os.path.join(proj, "broll")
    if os.path.isdir(bdir):
        for p in sorted(os.listdir(bdir)):
            if os.path.splitext(p)[1].lower() in (".mp4", ".mov", ".m4v", ".mkv", ".webm"):
                bro.append("broll/" + p)

    # ---- 5. meta.json（保留用户已改的字段）----
    meta_p = os.path.join(proj, "meta.json")
    meta = {}
    if os.path.isfile(meta_p):
        try:
            meta = json.load(open(meta_p, encoding="utf-8"))
        except Exception:
            meta = {}
    meta.update({
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "talk": talk_out,
        "voice": voice,
        "fps": meta.get("fps", 30),
        "duration": round(dur, 3),
        "sourceSize": [vs[0].get("width"), vs[0].get("height")],
        "script": script,
        "broll": bro,
    })
    cam = meta.get("cam", {})
    cam.setdefault("enabled", not cam_off)
    cam.setdefault("size", 356)
    cam.setdefault("x", 785)
    cam.setdefault("y", 1440)
    if cam_center:
        cam["center"] = cam_center
    meta["cam"] = cam
    with open(meta_p, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print("[ok] ffmpeg  " + ffmpeg)
    print("[ok] 口播    %s  %.2fs  %dx%d" % (os.path.basename(talk_out), dur,
                                            vs[0].get("width") or 0, vs[0].get("height") or 0))
    print("[ok] 音轨    voice.wav 16k 单声道")
    print("[ok] B-roll  %d 条%s" % (len(bro), ("：" + "、".join(os.path.basename(b) for b in bro)) if bro else "（无，全部走动效幕）"))
    print("[next] 写 plan.json（幕规划），再跑 align.py")


if __name__ == "__main__":
    main()
