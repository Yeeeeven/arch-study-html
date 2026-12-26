# Arch & Study HTML（三模式交互精讲 · v1.9.0）

基于 [QingYunA/answer-me-with-html](https://github.com/QingYunA/answer-me-with-html)（`template: doc`, `theme: paper`）的 Antigravity 上层增强插件，并已合并原 `cn-video-summary` 的音视频抓取流水线。

一套插件覆盖三种高频学习场景：
- **`arch` 模式（代码架构精讲）**：拆解陌生工程源码（STM32 / FreeRTOS / 外设驱动分层 / Bootloader）。
- **`review` 模式（零基础学习 / 期末复习书）**：把复习资料、PPT 和期末试卷做成**像书一样可逐章翻阅的离线交互教材**。
- **`video` 模式（视频 / 播客 → 交互复习书）**：输入 B 站 / 小宇宙 / 抖音 / 小红书 / YouTube 等链接或 BV 号，先经 3 级流水线抓字幕/转写/关键帧，再直接编译成带悬停解释、真分式公式、翻页条与动画的离线复习书。
- **`zero-base` 叠加开关（0 基础精讲模式 · 默认关闭）**：**仅在用户明确说出「0 基础模式 / 讲非常细 / 多出讲解视频 / zero-base」时开启**。开启后零跳跃拆解每个前置概念、每章生成多段 1–2 分钟的 `3b1b` 配音讲解短视频（先出齐网页播放器，`.mp4` 按需压制），配齐 `steps`/`annot`/`ask` 与蓝图墙，并先交付第 1 章切片验收节奏。

> **前置依赖**：
> 1. 必选：本仓库不包含 `answer-me-with-html` 源码，仅调用本机已安装的 `am.mjs`。请先安装 [QingYunA/answer-me-with-html](https://github.com/QingYunA/answer-me-with-html)（需 Node.js 20+）。
> 2. 可选（仅 `video` 模式）：需要独立 Python 环境（默认约定 `D:\cn-video-summary\venv\Scripts\python.exe` 或 `CVS_HOME`）、`ffmpeg` 与 `yt-dlp`；无字幕兜底需本地 GPU `FunASR`。

---

## 核心特性
- **防脑雾双栏总览 + 书本式结构**：`00-全书目录与考点地图.html`（顶部 sticky 胶囊导航 + 左宽交互式 SVG 架构图 + 右推荐阅读顺序清单，下方附真题矩阵与动画入口）+ `01~0N` 独立精讲页 + **`--nav` 自动注入 `← 上一章 / 回目录 / 下一章 →` 翻页条**。
- **可点击内部框图 & 电路图**：每章顶部自带纸张风内部 SVG 框图（单击方块直跳 `#panel-X`）；高频画图考点配深浅主题通吃的浅色底卡 SVG 原理图/波形图（`<tspan>` 斜体变量与真上下标）。
- **教科书级公式排版**：原生 Temml MathML 真分式与上下标，自动跳过 `<math>` 节点防悬停词库破坏公式；表格内防折行。
- **视频 3 级抓取流水线**（合并自 `cn-video-summary`）：
  1. 字幕直取（B 站 CC/AI 字幕 / `yt-dlp`）；
  2. 本地免费 GPU `FunASR` 转录 + `ffmpeg` 场景切分去重关键帧（`--visual`）；
  3. 可选 Gemini API 多模态精读（`--engine gemini`）。
- **闭卷验收、计算专项、蓝图看板、3b1b 短视频、语音抽背与一页 A4 速查**：支持开工先定目标与计划（不排通宵）、`有据 / 孤证 / 漏划` 重点交叉核对与 `[未核]` 标注、全套统一 sticky 胶囊导航（打印自动隐藏）、独立 `0X-计算题专项训练.html`（步骤作答框 + `localStorage` 草稿 + 不剧透分步提示 + 一键复制回贴批改，数值先脚本验算）、`98-全模块蓝图速查墙.html`（`sheet` + `blueprint`，支持 `kv`/`callout`/`timeline`/`limits`/`chart`/`state`/`annot` 与 `{table sort filter}`）、`steps` 图+代码联动步进器、`ask` 页内单/多选抽测、可选 `am video --theme 3b1b`（D 盘 venv `edge-tts` 云希自然中文配音 + `ffmpeg`，支持章节条跳转与 `--mp4` 导出 1080p 真视频）、`<details class="self-quiz">` 折叠自测卡、可选 `语音抽背提示词.txt`，以及 `99-考前一页A4速查.html/.pdf`（`am export --pdf` 导出打印版，`--nav` 自动跳过 `99-` 前缀）与可选 `am serve --lan` 局域网阅读脚本。
- **视频原片 1080p 关键帧优先 & 串台字幕校验**：抓完字幕必抽查首尾与时长（串台/广告立即切本地 RTX 4070 `FunASR` 重转真音频）；涉及原理图/电路图/波形图/时序表优先直截 1080p 原片关键帧内嵌进离线 HTML。
- **IDE 级悬停浮窗（`enhance-arch-html.mjs`）**：
  - 按需注入 VS Code Dark+ C 语言高亮；
  - 淡黄浮窗：**0.75 秒弹出 / 单击固定 / 标题栏拖动 / 窗内虚线词继续下钻**；
  - `review` / `video` 模式支持中文与符号术语匹配、正文扫描、`必考`/`高频`/`易错` 下划线配色与独立易错栏，无 `code` 字段自动隐藏代码框；
  - 自动去 UTF-8 BOM、防 `$&` 误替换、自动写入精确 CSP `sha256` 哈希白名单、自动检测 `DEL=` 删除线风险。

---

## 安装步骤

1. **安装前置编译器**：安装 [QingYunA/answer-me-with-html](https://github.com/QingYunA/answer-me-with-html)（确保本机能找到 `am.mjs`）。
2. **挂载本插件到 Antigravity 插件目录**：
   - **Windows（PowerShell，推荐放 D 盘再用 Junction 挂载）**：
     ```powershell
     git clone https://github.com/Yeeeeven/arch-study-html.git D:\plugins\arch-study-html
     New-Item -ItemType Junction -Path "$env:USERPROFILE\.gemini\config\plugins\arch-study-html" -Target "D:\plugins\arch-study-html"
     ```
   - **macOS / Linux**：
     ```bash
     git clone https://github.com/Yeeeeven/arch-study-html.git ~/.gemini/config/plugins/arch-study-html
     ```
3. 重启 Antigravity 开启新会话即可识别 `arch-study-html`。

---

## 视频模式（`video`）可选环境安装

> 如果只使用 **`arch` 代码精讲** 或 **`review` 文档/试卷复习书** 模式，**不需要安装下列任何 Python 依赖**。

`video` 模式的 3 级流水线按需选装（建议通过环境变量 `CVS_HOME` 指定独立目录，例如 `D:\cn-video-summary`，避免占用系统盘）：

| 层级 | 需要安装什么 | 适用场景 |
|---|---|---|
| **基础层（必装，才跑得起 `video`）** | Python 3.10+ 独立 `venv`、`yt-dlp`、`ffmpeg`、`requests`、`pillow`、`imagehash` | 抓字幕直取（B 站 CC/AI、YouTube 等）+ `--visual` 提取去重关键帧 |
| **本地语音兜底（可选）** | `torch`（CUDA 版）+ `funasr` + `modelscope` | 视频无字幕或平台返回错误字幕时，走免费本地 GPU 语音转文字 |
| **多模态精读（可选）** | `google-genai` + 环境变量 `GEMINI_API_KEY` | `--engine gemini` 深度读屏与听音 |

### Windows（PowerShell）快速搭建示例

```powershell
# 1. 创建独立目录与虚拟环境（推荐放 D 盘）
$env:CVS_HOME = "D:\cn-video-summary"
python -m venv "$env:CVS_HOME\venv"
$PY = "$env:CVS_HOME\venv\Scripts\python.exe"

# 2. 安装基础抓取与关键帧依赖
& $PY -m pip install -U yt-dlp requests pillow imagehash
# 若本机没有 ffmpeg，可用 winget 安装：
winget install --id Gyan.FFmpeg -e

# 3. （可选）无字幕本地 GPU 转写
& $PY -m pip install funasr modelscope

# 4. （可选）Gemini API 多模态分析
& $PY -m pip install google-genai

# 5. 环境体检（查看 ffmpeg / CUDA / FunASR / B站登录 / 磁盘空间）
& $PY skills\arch-study-html\scripts\fetch_video.py doctor
```

- **B 站解锁 AI 字幕（可选）**：运行 `fetch_video.py login-bili --timeout 180` 官方扫码登录，凭据仅保存在本地 `$CVS_HOME\secrets\`，不会入库或回显。
- **提醒**：部分多 P 视频上平台接口偶尔会返回时长不匹配的串台字幕；如发现 `transcript.txt` 时长异常，可配合 `--visual` 读关键帧，或改用本地 `transcribe.py`（`FunASR`）重转真音频。

---

## 对话使用示例（直接复制）

### 1. 代码架构精讲（`arch` 模式）
> 帮我用 `arch-study-html` 把这个 STM32/FreeRTOS 工程做成一套交互式架构精讲 HTML，要求先查真实源码和头文件，配可点击内部框图、悬停看函数/宏定义弹窗和硬件原理图动画。

### 2. 课程复习 / 期末备考（`review` 模式）
> 这是我的复习资料/PPT 和历年期末试卷，请用 `arch-study-html` 的 `review` 模式做成一套零基础书本式复习 HTML：先核对文档真实页数，带总览路线图、上下章翻页条、重点词悬停解释与易错栏、SVG 电路/波形图和互动动画。

### 3. 在线视频 / 播客（`video` 模式）
> 帮我用 `arch-study-html` 的 `video` 模式读取这个 B 站课程视频（提取关键帧），直接编译成带 `[MM:SS]` 时间戳、悬停概念解释、真分式公式和上下章翻页条的交互式复习书：<视频链接>

---

## CLI 用法（`enhance-arch-html.mjs`）

```bash
# 源码架构精讲（默认 arch）
node skills/arch-study-html/scripts/enhance-arch-html.mjs \
  --dir <输出目录> --mode arch [--symbols <symbols.json>] [--links <links.json>]

# 通用学习 / 期末复习 / 视频复习书模式
node skills/arch-study-html/scripts/enhance-arch-html.mjs \
  --dir <输出目录> --mode review --nav [--toc 00-全书目录与考点地图.html] [--symbols <concepts.json>] [--links <links.json>]
```

视频抓取命令详见 [references/video-pipeline.md](./skills/arch-study-html/references/video-pipeline.md) 与 [references/platforms.md](./skills/arch-study-html/references/platforms.md)。

---

## License

[MIT](./LICENSE)
