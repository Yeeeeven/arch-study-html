# Arch & Study HTML（三模式交互精讲 · v1.4.0）

基于 [QingYunA/answer-me-with-html](https://github.com/QingYunA/answer-me-with-html)（`template: doc`, `theme: paper`）的 Antigravity 上层增强插件，并已合并原 `cn-video-summary` 的音视频抓取流水线。

一套插件覆盖三种高频学习场景：
- **`arch` 模式（代码架构精讲）**：拆解陌生工程源码（STM32 / FreeRTOS / 外设驱动分层 / Bootloader）。
- **`review` 模式（零基础学习 / 期末复习书）**：把复习资料、PPT 和期末试卷做成**像书一样可逐章翻阅的离线交互教材**。
- **`video` 模式（视频 / 播客 → 交互复习书）**：输入 B 站 / 小宇宙 / 抖音 / 小红书 / YouTube 等链接或 BV 号，先经 3 级流水线抓字幕/转写/关键帧，再直接编译成带悬停解释、真分式公式、翻页条与动画的离线复习书。

> **前置依赖**：
> 1. 必选：本仓库不包含 `answer-me-with-html` 源码，仅调用本机已安装的 `am.mjs`。请先安装 [QingYunA/answer-me-with-html](https://github.com/QingYunA/answer-me-with-html)（需 Node.js 20+）。
> 2. 可选（仅 `video` 模式）：需要独立 Python 环境（默认约定 `D:\cn-video-summary\venv\Scripts\python.exe` 或 `CVS_HOME`）、`ffmpeg` 与 `yt-dlp`；无字幕兜底需本地 GPU `FunASR`。

---

## 核心特性
- **书本式双层结构**：`00-全书目录与考点地图.html` + `01~0N` 独立精讲页 + **`--nav` 自动注入 `← 上一章 / 回目录 / 下一章 →` 翻页条**。
- **可点击内部框图 & 电路图**：每章顶部自带纸张风内部 SVG 框图（单击方块直跳 `#panel-X`）；高频画图考点配深浅主题通吃的浅色底卡 SVG 原理图/波形图（`<tspan>` 斜体变量与真上下标）。
- **教科书级公式排版**：原生 Temml MathML 真分式与上下标，自动跳过 `<math>` 节点防悬停词库破坏公式；表格内防折行。
- **视频 3 级抓取流水线**（合并自 `cn-video-summary`）：
  1. 字幕直取（B 站 CC/AI 字幕 / `yt-dlp`）；
  2. 本地免费 GPU `FunASR` 转录 + `ffmpeg` 场景切分去重关键帧（`--visual`）；
  3. 可选 Gemini API 多模态精读（`--engine gemini`）。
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
     git clone https://github.com/huangyiwen532-coder/arch-study-html.git D:\plugins\arch-study-html
     New-Item -ItemType Junction -Path "$env:USERPROFILE\.gemini\config\plugins\arch-study-html" -Target "D:\plugins\arch-study-html"
     ```
   - **macOS / Linux**：
     ```bash
     git clone https://github.com/huangyiwen532-coder/arch-study-html.git ~/.gemini/config/plugins/arch-study-html
     ```
3. 重启 Antigravity 开启新会话即可识别 `arch-study-html`。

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
