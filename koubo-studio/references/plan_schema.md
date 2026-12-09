# plan.json 字段全表

顶层：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `fps` | number | 否 | 默认 30，不建议改 |
| `scenes` | array | 是 | 幕列表，顺序即时间顺序 |

每幕公共字段：

| 字段 | 类型 | 适用 | 说明 |
|---|---|---|---|
| `type` | string | 全部 | `motion`（默认）/ `broll` / `talk` |
| `text` | string | 全部 | ★ 该幕对应的口播原文，逐字照抄 |
| `showCam` | bool | motion | 是否叠右下圆形口播窗，默认 false |
| `pill` | string | motion | 左上角小标签；留空则该位置空着 |
| `mark` | string | broll | 右下角角标，如"实拍 · 门店" |
| `clip` | string | broll | 空镜相对路径，如 `broll/01_门店.mp4` |

`motion` 幕另有：

| 字段 | 类型 | 说明 |
|---|---|---|
| `template` | string | `hero` / `list` / `compare` / `data` / `flow` / `quote` |
| `title` | string[] | 1–2 行标题；第 2 行自动青色。行内可用 `*词*` 局部高亮 |
| `sub` | string | 副标题 |
| `fields` | object | 模板专属，见下 |

## 各模板的 fields

### hero
无需 fields。`title` + `sub` 即可，金色短线自动出现。

### list
```json
"fields": { "items": [
  { "t": "卡片标题", "d": "一句解释（可省）" }
]}
```
2–4 条。4 条时自动降字号与间距。

### compare
```json
"fields": {
  "left":  { "tag": "以 为", "h": "两行内的判断", "d": "一句补充" },
  "right": { "tag": "其 实", "h": "反转后的判断", "d": "一句补充" }
}
```
右侧自动青色描边高亮。

### data
```json
"fields": {
  "rows": [
    { "k": "瞳高 标准", "v": "24 mm" },
    { "k": "瞳高 实测", "old": "24 mm", "new": "26 mm" },
    { "k": "有效光度", "old": "-3.00", "new": "-3.42" }
  ],
  "note": "参数示意，实际以验光单为准"
}
```
`v` 用于单值；`old`+`new` 用于变更值（旧值灰划线，新值金色）。建议 3–5 行。

### flow
```json
"fields": { "steps": [ { "name": "验光", "d": "先量瞳高瞳距" } ] }
```
正好 3 步。

### quote
```json
"fields": { "lines": [
  { "text": "好镜片" },
  { "text": "解决不了", "style": "under" },
  { "text": "量错的瞳距", "style": "hl" }
]}
```
`style`：`plain`（墨蓝）/ `under`（琥珀下划底）/ `hl`（青色）。2–3 行，每行 ≤9 字。

## 对齐原理（为什么 text 必须逐字照抄）

没有用语音识别。`align.py` 用能量检测找出「正在说话」的所有片段，再按字宽把全文铺到这些片段上，
停顿处不占字幕时间。所以：

- 脚本少一句 → 后面的幕全部提前
- 脚本多一句 → 后面的幕全部滞后
- 改了说法但意思不变 → 字数变了，同样会漂移

`align.py` 输出的「字/秒」是最好的体检指标：中文正常 4–6.5 字/秒，超过 7.6 或低于 2.6 就是那一句不对。

## 手工微调

幕边界会自动吸附到最近的停顿中点（±1.2s）。若某幕仍然切早了/切晚了，
直接改 `timeline.json` 里的 `t0` / `t1`（相邻两幕要一起改，保持无缝），再跑 render 即可，
不需要重跑 align。
