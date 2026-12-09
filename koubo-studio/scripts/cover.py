"""Create a 9:16 cover from the original talking-head footage and script."""

import subprocess
import unicodedata

WIDTH, HEIGHT = 1080, 1920
LINE_WIDTH = 20
PHOTO = (
    "scale=1080:1190:force_original_aspect_ratio=increase:force_divisible_by=2,"
    "crop=1080:1190:(iw-ow)/2:(ih-oh)*0.26,setsar=1"
)
SAMPLE_SIZE = 64


def text_width(text):
    return sum(2 if unicodedata.east_asian_width(c) in "WFA" else 1 for c in text)


def split_title(title):
    if text_width(title) <= LINE_WIDTH:
        return [title]
    splits = [
        (title[:i].rstrip(), title[i:].lstrip())
        for i in range(1, len(title))
        if not (title[i - 1].isascii() and title[i].isascii()
                and title[i - 1].isalnum() and title[i].isalnum())
        and title[i] not in "，。？！、：；）》】"
        and title[i - 1] not in "（《【"
    ]
    fitting = [(a, b) for a, b in splits if a and b and
               max(text_width(a), text_width(b)) <= LINE_WIDTH]
    if not fitting:
        return []
    def split_cost(pair):
        left, right = pair
        natural_break = left.endswith(("，", "、", "：", ",", " ")) or right.startswith(
            ("还是", "为什么", "怎么办", "怎么选", "该怎么"),
        )
        return abs(text_width(left) - text_width(right)) - (8 if natural_break else 0)

    return list(min(fitting, key=split_cost))


def cover_title(segments, override):
    if override and override.strip():
        return override.strip()

    clean = [line.strip(" 。！!；;") for line in segments]
    greetings = ("大家好", "哈喽", "欢迎", "点赞", "关注我", "评论区", "我是")
    candidates = [line for line in clean if line and not line.startswith(greetings)]
    opening = (candidates or clean)[:4]
    questions = [line for line in opening if line.endswith(("？", "?"))]
    for line in questions + opening:
        if text_width(line) >= 8 and split_title(line):
            return line
        for mark in "，、：,:":
            phrase = line.split(mark, 1)[0].strip()
            if text_width(phrase) >= 10 and split_title(phrase):
                return phrase
    return "选镜配镜指南"


def layout_title(title):
    text = " ".join(title.split())
    lines = split_title(text)
    if not lines:
        line_limit = max(24, (text_width(text) + 3) // 4 + 1)
        row = ""
        width = 0
        for char in text:
            units = text_width(char)
            if width + units > line_limit and char not in "，。？！、：；）》】,.?!:;":
                break_at = max(row.rfind(mark) for mark in "，、；：,;: ")
                if break_at >= len(row) * 0.65:
                    lines.append(row[:break_at + 1].strip())
                    row = row[break_at + 1:].lstrip()
                    width = text_width(row)
                else:
                    lines.append(row.strip())
                    row, width = "", 0
            row += char
            width += units
        if row.strip():
            lines.append(row.strip())
    size = min(86, 1720 // max(map(text_width, lines)), 225 // len(lines))
    return lines, max(1, size)


def command(ffmpeg, talk, moment):
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{moment:.6f}",
            "-i", str(talk), "-map", "0:v:0", "-an", "-frames:v", "1"]


def choose_frame(ffmpeg, talk, duration):
    times = sorted({round(max(0, min(duration - 0.08, moment)), 3)
                    for moment in (0.35, 0.85, 1.5, 2.2, min(3.0, duration * 0.28))})
    samples = []
    for moment in times:
        pixels = subprocess.check_output(command(ffmpeg, talk, moment) + [
            "-vf", f"{PHOTO},scale={SAMPLE_SIZE}:{SAMPLE_SIZE},format=gray",
            "-c:v", "rawvideo", "-threads", "1", "-f", "rawvideo", "-",
        ])
        if len(pixels) != SAMPLE_SIZE ** 2:
            continue
        average = sum(pixels) / len(pixels)
        contrast = (sum((pixel - average) ** 2 for pixel in pixels) / len(pixels)) ** 0.5
        exposure_penalty = max(0, 42 - average) + max(0, average - 219)
        score = min(contrast, 60) - exposure_penalty * 3
        samples.append((score, -moment))
    if not samples:
        raise ValueError("口播视频无法提取可用封面帧。")
    return -max(samples)[1]


def title_overlay(path, title, font):
    lines, size = layout_title(title)
    step = size + 18
    first_y = 1398 - ((len(lines) - 1) * step + size) // 2
    table = (
        f"[Script Info]\nScriptType: v4.00+\nPlayResX: {WIDTH}\nPlayResY: {HEIGHT}\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Cover,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00172132,&H00000000,"
        "-1,0,0,0,100,100,1,0,1,0,0,7,0,0,0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    for i, line in enumerate(lines):
        text = line.translate(str.maketrans({"{": "｛", "}": "｝", "\\": "＼"}))
        color = "" if i == 0 else r"\1c&HFFF0C1&"
        table += (
            "Dialogue: 0,0:00:00.00,0:00:01.00,Cover,,0,0,0,,"
            f"{{\\pos(80,{first_y + i * step}){color}}}{text}\n"
        )
    path.write_text(table, encoding="utf-8-sig")


def render_cover(ffmpeg, work, talk, duration, title, moment, font, output):
    if moment is None:
        moment = choose_frame(ffmpeg, talk, duration)
    title_overlay(work / "cover-title.ass", title, font)
    filters = (
        f"{PHOTO},setpts=PTS-STARTPTS,"
        f"pad={WIDTH}:{HEIGHT}:0:0:0x101A2B,"
        "drawbox=x=80:y=1257:w=88:h=8:color=0x80DAD8:t=fill,"
        "ass=cover-title.ass"
    )
    subprocess.run(command(ffmpeg, talk, moment) + [
        "-filter_threads", "2", "-vf", filters, "-c:v", "mjpeg", "-q:v", "2",
        "-update", "1", "-y", str(output),
    ], cwd=work, check=True)
    if not output.is_file() or output.stat().st_size == 0:
        raise ValueError("封面未生成。请换一帧口播画面后重试。")
    return moment
