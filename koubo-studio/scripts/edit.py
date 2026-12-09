#!/usr/bin/env python3
"""Render a vertical talking-head video with script-timed cutaways."""

import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from align import detect_runs, global_map, read_wav, rms_series, split_cues
from cover import cover_title, render_cover

FPS = 30
WIDTH, HEIGHT = 1080, 1920
VIDEO_TYPES = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
TOPICS = (
    ("验光", "电脑验光", "视力表", "检查", "屈光", "验光仪"),
    ("试戴", "选框", "挑镜框", "镜架", "镜框", "鼻托", "镜腿"),
    ("加工", "磨边", "装配", "磨片", "加工机"),
    ("清洁", "洗眼镜", "擦拭", "清洗", "清洁布"),
    ("镜片", "反光", "镀膜", "离焦", "渐进", "镜片展示"),
    ("门店", "店内", "展柜", "柜台", "环境", "门头"),
)


def run(args, cwd=None):
    return subprocess.run([str(arg) for arg in args], cwd=cwd, check=True)


def probe(ffprobe, path):
    result = subprocess.check_output([
        ffprobe, "-v", "error", "-show_entries",
        "format=duration:stream=codec_type,duration", "-of", "json", str(path),
    ], encoding="utf-8")
    data = json.loads(result)
    streams = {s["codec_type"]: s for s in reversed(data.get("streams", []))}
    video = streams.get("video")
    if video is None:
        raise ValueError(f"没有视频画面：{path.name}")
    length = float(video.get("duration") or data["format"]["duration"])
    if not math.isfinite(length) or length <= 0:
        raise ValueError(f"视频时长无效：{path.name}")
    return length, "audio" in streams


def script_segments(path):
    text = path.read_text(encoding="utf-8-sig").strip()
    parts = re.split(r"(?<=[。！？!?；])(?=[^。！？!?；])|\n+", text)
    return [" ".join(part.split()) for part in parts if part.strip()]


def read_matches(path, segments, clips):
    if path is None:
        return None
    matches = {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, list):
        raise ValueError("匹配表需要是 JSON 数组")
    for item in data:
        index = item["segment"]
        name = item["clip"]
        source_start = float(item.get("source_start", 0))
        if type(index) is not int or not 1 <= index <= len(segments) or index in matches:
            raise ValueError(f"匹配表的句号无效或重复：{index}")
        if name not in clips or not math.isfinite(source_start) or source_start < 0:
            raise ValueError(f"空镜名称或起点无效：{name}")
        matches[index] = (name, source_start)
    return matches


def score(line, name):
    return sum(
        sum(len(word) for word in group if word in line)
        for group in TOPICS if any(word in name for word in group)
    ) + (2 if len(name) >= 2 and name in line else 0)


def plan_cutaways(segments, starts, times, total, clips, matches):
    used = set()
    cuts = []
    for i, line in enumerate(segments, 1):
        first = times[starts[i - 1]][0]
        last = times[starts[i] - 1][1]
        start = max(1.6, first - 0.10, cuts[-1]["end"] + 0.9 if cuts else 0)
        stop = min(total - 1.6, last + 0.06, start + 4.2)
        if stop - start < 1.25 or len(cuts) >= 8:
            continue
        if matches is not None:
            if i not in matches:
                continue
            name, source_start = matches[i]
        else:
            if i == 1 or i == len(segments):
                continue
            candidates = sorted(
                (name for name in clips if name not in used),
                key=lambda name: (-score(line, Path(name).stem), name),
            )
            if not candidates or not score(line, Path(candidates[0]).stem):
                continue
            name, source_start = candidates[0], 0
        stop = min(stop, start + clips[name] - source_start)
        start_frame = math.ceil(start * FPS)
        end_frame = math.floor(stop * FPS + 1e-6)
        if end_frame - start_frame < math.ceil(1.25 * FPS):
            continue
        cuts.append({
            "segment": i, "text": line, "clip": name,
            "start": start_frame / FPS, "end": end_frame / FPS,
            "source_start": source_start,
        })
        used.add(name)
    return cuts


def ass_time(seconds):
    centiseconds = round(seconds * 100)
    minutes, seconds = divmod(centiseconds, 6000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds // 100:02d}.{seconds % 100:02d}"


def subtitle_file(path, segments, starts, times, font):
    header = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Talk,{font},58,&H00FFFFFF,&H00FFFFFF,&H00151A24,&H80000000,"
        "-1,0,0,0,100,100,1,0,1,3,1,2,80,80,255,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events = []
    for offset, segment in zip(starts, segments):
        for left, right, caption in split_cues(segment):
            start, stop = times[offset + left][0], times[offset + right - 1][1]
            if round(stop * 100) > round(start * 100):
                caption = caption.translate(str.maketrans({"{": "｛", "}": "｝", "\\": "＼"}))
                events.append(f"Dialogue: 0,{ass_time(start)},{ass_time(stop)},Talk,,0,0,0,,{caption}")
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8-sig")


def render(ffmpeg, work, talk, folder, cuts, output, total):
    crop = (
        f"fps={FPS},scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase:"
        f"force_divisible_by=2,crop={WIDTH}:{HEIGHT},setsar=1,format=yuv420p"
    )
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-filter_complex_threads", "2", "-i", talk]
    filters = [f"[0:v]setpts=PTS-STARTPTS,{crop}[base0]"]
    for i, cut in enumerate(cuts, 1):
        length = cut["end"] - cut["start"]
        args.extend(["-ss", f'{cut["source_start"]:.6f}', "-t", f"{length:.6f}",
                     "-i", folder / cut["clip"]])
        start, end = cut["start"], cut["end"]
        filters.append(f"[{i}:v]setpts=PTS-STARTPTS,{crop},setpts=PTS+{start:.6f}/TB[b{i}]")
        filters.append(
            f"[base{i-1}][b{i}]overlay=eof_action=pass:repeatlast=0:"
            f"enable='gte(t,{start:.6f})*lt(t,{end:.6f})'[base{i}]"
        )
    filters.append(f"[base{len(cuts)}]ass=captions.ass[out]")
    run(args + ["-filter_complex", ";".join(filters), "-map", "[out]", "-map", "0:a:0",
                "-t", f"{total:.6f}", "-c:v", "libx264", "-preset", "fast",
                "-crf", "20", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                output], cwd=work)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", required=True, type=Path)
    parser.add_argument("--talk", required=True, type=Path)
    parser.add_argument("--broll", required=True, type=Path)
    parser.add_argument("--matches", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--cover-title", help="覆盖自动封面标题")
    parser.add_argument("--cover-time", type=float, help="口播源视频的截帧秒数")
    parser.add_argument("--font", default="Microsoft YaHei" if os.name == "nt" else "Noto Sans CJK SC")
    args = parser.parse_args()
    ffmpeg = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    ffprobe = os.environ.get("FFPROBE") or shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        parser.error("需要带 libass 和 libx264 的 FFmpeg。请将 ffmpeg 和 ffprobe 加入 PATH。")
    if not args.broll.is_dir() or not args.script.is_file() or not args.talk.is_file():
        parser.error("请检查脚本、口播文件和空镜目录的路径。")
    if args.output.suffix.lower() != ".mp4" or "," in args.font or "\n" in args.font:
        parser.error("输出需为 MP4，字幕字体名不能包含逗号或换行。")
    talk, folder, output = map(Path.resolve, (args.talk, args.broll, args.output))
    if output == talk or output.parent == folder:
        parser.error("输出路径与输入素材冲突。")
    total, has_audio = probe(ffprobe, talk)
    if not has_audio:
        parser.error("口播视频没有音轨。请使用带人声的口播视频。")
    segments = script_segments(args.script)
    if not segments:
        parser.error("脚本为空。请提供与口播一致的 UTF-8 逐字稿。")
    title = cover_title(segments, args.cover_title)
    if args.cover_time is not None and not 0 <= args.cover_time < total:
        parser.error("封面截帧时间必须在口播视频时长内。")
    clips = {
        path.name: probe(ffprobe, path)[0] for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in VIDEO_TYPES
    }
    matches = read_matches(args.matches, segments, clips)
    cover = output.with_name(f"{output.stem}.cover.jpg")
    if any(cover.resolve() == source.resolve() for source in (args.script, args.matches) if source):
        parser.error("封面输出路径与输入文件冲突。")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="koubo-", dir=output.parent) as temp:
        work = Path(temp)
        voice = work / "voice.wav"
        run([ffmpeg, "-hide_banner", "-loglevel", "error", "-i", talk, "-vn",
             "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", voice])
        sr, raw = read_wav(str(voice))
        rms, hop = rms_series(raw, sr)
        runs = [(a, min(b, total)) for a, b in detect_runs(rms, hop) if a < total]
        if not runs:
            parser.error("未检测到可对齐的人声，请检查口播音轨。")
        starts, times = global_map(segments, runs)
        cuts = plan_cutaways(segments, starts, times, total, clips, matches)
        subtitle_file(work / "captions.ass", segments, starts, times, args.font)
        staged_cover = work / "cover.jpg"
        cover_frame = render_cover(
            ffmpeg, work, talk, total, title, args.cover_time, args.font, staged_cover,
        )
        staged = work / "render.mp4"
        render(ffmpeg, work, talk, folder, cuts, staged, total)
        rendered_duration, rendered_audio = probe(ffprobe, staged)
        if not rendered_audio or abs(rendered_duration - total) > 0.25:
            raise ValueError("自检失败：成片音轨缺失或成片时长与口播差异超过 0.25 秒。")
        manifest = {
            "duration": rendered_duration, "segments": segments, "cutaways": cuts,
            "cover": {"file": cover.name, "title": title, "source_time": cover_frame},
        }
        report = output.with_suffix(".json")
        (work / "report.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        staged.replace(output)
        staged_cover.replace(cover)
        (work / "report.json").replace(report)
    print(f"成片：{output} | {rendered_duration:.2f} 秒 | 插入空镜 {len(cuts)} 段")
    print(f"封面：{cover} | {title}")
    if not cuts:
        print("这一版未插入空镜。可检查空镜文件名、语句匹配或素材时长。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f"出片失败：{error}")
