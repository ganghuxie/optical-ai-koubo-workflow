---
name: koubo-studio
description: 口播成片工坊 —— 输入口播视频（真人或数字人）+ 逐字脚本 + 若干空镜头，自动产出 1080×1920 竖屏成片和视频号封面：字幕对齐人声、B-roll 全屏插入、封面取帧及标题排版。适用于数字人口播、脚本加空镜出片、口播剪辑和配视频号封面。
agent_created: true
---

# 口播成片工坊

## 快速出片

适用于用户直接给了逐字稿、单条带人声的口播视频和空镜，要求自动剪成一条成片。优先运行本节。下方的分镜和动效流程用于明确要求圆形口播窗、知识卡等样式的任务。

1. 如在对话中收到仓库链接，下载完整仓库，保留各目录。确认能访问用户素材，选定脚本、口播主视频和空镜目录。逐字脚本为 UTF-8 纯正文，保留原有语句。
2. 检查 Python 3.10+、FFmpeg 和 ffprobe 能否运行。若已安装但不在 PATH，可设置 `FFMPEG` 和 `FFPROBE` 指向二进制文件。FFmpeg 需支持 libass、libx264。Windows 默认字幕使用 Microsoft YaHei，其他平台默认 Noto Sans CJK SC。
3. 文件名能表达空镜内容时，先用默认规则。若空镜文件名无意义，且当前环境能读画面，按需要用 FFmpeg 抽帧并观察画面，根据台词和镜头实际内容写 `matches.json`。选画面稳定的一段，按每句最多一条空镜匹配。空镜和台词无关时，留空以保留口播镜头。
4. 先检查聊天消息。用户给出视频标题时，将标题原文通过 `--cover-title` 传入，保留措辞和标点。长标题由排版自动换行、缩字号。聊天里没有视频标题时，通读脚本，自行提炼一句具体标题并传入 `--cover-title`。优先使用片中讲到的物件、动作或顾客实际问题，尽量在约 20 个汉字以内。直接运行脚本且省略该参数时，程序从口播稿选择标题。默认从口播开头几秒挑取亮度和对比较合适的画面。能看到画面时检查人物表情与构图，需要时通过 `--cover-time` 指定口播源视频截帧时间。
5. 执行以下命令。检查 MP4、同名 JSON 和 `成片.cover.jpg`，再回看开场、每处切入切出和结尾。封面要核对文字、人脸和居中裁切后的显示。若报告插入 0 段，检查素材主题和长度。有能配的素材时重新匹配后再输出。

```bash
python koubo-studio/scripts/edit.py --script "脚本.txt" --talk "口播.mp4" --broll "空镜目录" --output "输出/成片.mp4"
```

指定标题时，例如加 `--cover-title "先验光还是先选框？"`。封面默认和成片同为 1080×1920，标题留在居中的内容区域。分享或主页的实际显示以视频号上传页预览为准。

自定义匹配时在命令中加 `--matches "matches.json"`。脚本按换行及句末标点切句，`segment` 从 1 开始。文件名写空镜目录下的完整文件名。可用 `source_start`（秒）跳过素材片头。显式匹配表覆盖默认规则，未指定的句子保留口播。

```json
[
  {"segment": 2, "clip": "01-验光仪.mp4", "source_start": 0.4},
  {"segment": 3, "clip": "02-试戴镜框.mp4"}
]
```

空镜按句子起止和声音停顿估算切点，首尾预留人物出镜，中间空镜之间也预留口播画面。空镜画面全屏覆盖，音轨持续使用主口播，自动裁切为 9:16 并加脚本字幕。素材不足以覆盖一段自然的镜头时，保留该处口播画面。返回成片、封面 JPG 和 JSON，说明实际用了几段空镜。

---

把「一段口播/数字人视频 + 一份逐字脚本 + 几个空镜头」变成一条能直接发的竖屏成片。
渲染全程离线：除 ffmpeg 外无第三方依赖，不需要 ASR 模型，不需要剪映。

## 何时用

- 用户给了口播视频（真人出镜或数字人）和脚本，要"配字幕、加动效、插空镜、出成片"
- 用户想批量产同风格口播视频（一套模板复用，只换文案）
- 用户要 1080×1920 竖屏、带专业质感字幕（不是随便拉个字幕条）

不适用：横屏、带货口播（需另一套版式）、纯图文、需要多机位精剪的片子。

## 交付物

`<工程>/成片.mp4` —— 1080×1920 / 30fps / h264+aac，时长与口播人声严格等长（±0.25s）。

---

## 四步流程（顺序不可颠倒）

### ① 建工程 → `scripts/new_project.py`

```bash
python <SKILL>/scripts/new_project.py "<工程目录>"
```

```
<工程>/
├── script.md        # ★ 逐字稿，一行为一句，与录音一字不差
├── talk.mp4         # 口播或数字人视频（多段用 talk_01.mp4、talk_02.mp4）
├── broll/           # 空镜头，01_xxx.mp4、02_xxx.mp4（可选）
└── bgm.mp3          # 可选
```

### ② 素材归位 → `scripts/prepare.py`

```bash
python <SKILL>/scripts/prepare.py "<工程目录>"           # 默认叠圆形口播窗
python <SKILL>/scripts/prepare.py "<工程目录>" --cam-off  # 不做圆窗
```

做四件事：定位 ffmpeg/ffprobe、多段口播自动拼接、抽 16k 单声道人声 `voice.wav`、写 `meta.json`。
找不到 ffmpeg 时按提示安装（Windows：`winget install Gyan.FFmpeg`），或设 `FFMPEG` / `FFPROBE` 环境变量。

### ③ 写 plan.json（唯一需要动脑的一步）

读 `script.md`，把口播切成若干幕，每幕指定模板与画面文字。完整字段见 `references/plan_schema.md`。

```json
{
  "fps": 30,
  "scenes": [
    { "type": "motion", "template": "hero", "showCam": true,
      "pill": "青少年近视管理",
      "title": ["同样配了离焦镜", "度数为什么稳不住"],
      "sub": "差别不在镜片，在验配这一步",
      "text": "同样配了离焦镜，为什么别人家孩子度数稳住了？" },

    { "type": "broll", "clip": "broll/01_门店.mp4", "mark": "实拍 · 门店",
      "text": "这副镜片从验光到取镜，要过六道工序。" },

    { "type": "motion", "template": "list", "showCam": true,
      "pill": "渐进验配",
      "title": ["戴渐进片头晕", "先排查这三件事"],
      "fields": { "items": [
        { "t": "瞳高没量准", "d": "视线落点偏了，边缘像差就进了视野" },
        { "t": "通道长度选错", "d": "拿远用区看电脑，怎么戴都晕" },
        { "t": "镜架前倾角不对", "d": "装到旧架子上，角度全变了" } ] },
      "text": "戴渐进片头晕，先排查这三件事。" }
  ]
}
```

**铁律**

1. 每幕 `text` 必须是口播原文的**连续片段**，逐字照抄，不改写、不合并、不遗漏。所有 `text` 按顺序拼起来要等于整篇口播稿 —— 这是对时的唯一依据。
2. `title` 是两行数组，**每行 ≤9 个汉字**；超出会自动缩字号，但不建议。
3. 幕数由内容定，经验值 **每 5–8 秒一幕**：60 秒片 8–12 幕，2 分钟片 18–26 幕。

### ④ 对时 + 出片 + 自检

```bash
python <SKILL>/scripts/align.py "<工程目录>"     # → timeline.json（幕边界 + 每条字幕秒数）
node   <SKILL>/assets/engine/render.mjs --project "<工程目录>"
python <SKILL>/scripts/verify.py "<工程目录>"
```

`align.py` 会打印每幕「字/秒」。**正常中文口播 4–6.5 字/秒**；出现 `语速异常` 标记说明该句脚本与录音对不上，回 ③ 修 `text`。

出全片前先出静帧核对画面，比整片重渲省时间：

```bash
node <SKILL>/assets/engine/render.mjs --project "<工程目录>" --stills 3,12,25,40
# 图在 <工程>/_stills/t*.jpg，逐张看过再出全片
```

---

## 六套动效模板

| template | 用途 | 关键字段 |
|---|---|---|
| `hero` | 开场钩子、转折 | `title`（2 行）、`sub`，金色短线自动加 |
| `list` | 三点清单、并列要点 | `fields.items[]`（2–4 条，4 条自动降密度） |
| `compare` | 以为／其实、左右对照 | `fields.left` / `fields.right`（各含 tag,h,d） |
| `data` | 具体数值、体检单式表格 | `fields.rows[]`（k,v 或 old→new）、`fields.note` |
| `flow` | 三步流程 | `fields.steps[]`（name,d） |
| `quote` | 金句、结论、停顿 | `fields.lines[]`（text + style: plain/under/hl） |

另有两种「非动效幕」：

- `broll` —— 空镜全屏，字幕下沉到安全区，右下角显示 `mark` 角标
- `talk` —— 口播人像全屏 + 字幕（不叠圆窗）

**模板判定**（照此执行，不要逐幕问用户）

| 段落特征 | 用哪个 |
|---|---|
| 首段、反问、反差开场 | `hero` |
| "三个/三点/第一第二"、并列症状或原因 | `list` |
| "以为是…其实"、"不是…而是" | `compare` |
| 出现度数／百分比／毫米／年份等具体数值 | `data` |
| "先…再…最后"、操作顺序 | `flow` |
| 段尾单句、≤12 字、需要停顿 | `quote` |
| 用户给了对应空镜头 | `broll` |
| 需要一直露脸、讲体验与信任 | `talk` |

---

## 视觉规范（已固化，非必要不改）

- 色板：暖白 `#F7F5F1` / 墨蓝 `#14304A` / 专业青 `#1F7A78` / 琥珀 `#BE8A2E`
- 分区：顶栏 84 · 标题 190 · 内容区 560–**1060 死线** · 字幕 1150 · 圆窗中心 (785,1440) 直径 356
- 字幕：单条 ≤13 字，深墨胶囊底 + 白字；文案里 `*关键词*` 自动转金黄
- 换主题色只改 `assets/engine/style.css` 的 `:root`；细节见 `references/design.md`

## 合规红线

- 不编数字：`data` 幕的数值必须来自用户脚本或用户提供的资料，否则改定性表述或标"示意"
- 不写疗效／绝对化承诺（治愈、第一、最好、保证不涨）
- 用户没给的品牌名、账号名、口号一律不加（`pill` 留空即可）
- 不出现顾客真实姓名、可识别的对比肖像

## 常见故障

| 现象 | 原因 | 处理 |
|---|---|---|
| `页面 60s 内仍未就绪` | 浏览器起不来 | 设 `BROWSER_EXE` 指向 Edge/Chrome |
| 字幕整体提前／滞后 | script.md 与录音不一致 | 看 align 的「字/秒」，修对应幕 `text` |
| 出现单字碎片字幕 | 语速过慢被停顿切开 | 把该幕短句合并 |
| 内容压到字幕 | 卡片 >4 条或标题过长 | 减条目或拆幕 |
| 圆窗里脸偏了 | 口播构图非居中 | 调 `meta.json` 的 `cam.x` / `cam.y` |
| 渲染慢 | CPU 逐帧渲染，2 分钟片约 8–10 分钟 | 正常；先用 `--stills` 验画面 |

更多见 `references/pitfalls.md`。

## 目录

```
koubo-studio/
├── SKILL.md
├── scripts/        prepare.py · align.py · verify.py · new_project.py
├── assets/engine/  index.html · overlay.html · style.css · templates.js · runtime.js · render.mjs · cdp.mjs
└── references/     plan_schema.md · design.md · pitfalls.md
```
