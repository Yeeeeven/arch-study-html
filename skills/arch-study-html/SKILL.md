---
name: arch-study-html
description: >-
  三模式交互精讲 HTML 生成技能（基于 answer-me-with-html 纸张风 doc 模板）。
  (1) arch 模式：把代码/嵌入式工程（STM32 / FreeRTOS / 驱动分层 / Bootloader）拆解成可点击总览 + 分模块精讲 + 源码悬停预览弹窗 + 硬件原理图动画。
  (2) review 模式：把任意学科的复习资料、PPT 与期末试卷拆解成零基础书本式考点总览 + 分章复习 + 正文重点词标色与 0.75s 悬停解释弹窗（含易错/考法）+ 互动动画直达按钮。
  (3) video 模式：接收 B 站 / 小宇宙 / 抖音 / 小红书 / YouTube 等视频或播客链接、BV 号或短链（b23.tv, v.douyin.com, xhslink.com），先用内置 3 级管线（字幕 -> 本地 GPU FunASR + ffmpeg 关键帧 -> 可选 Gemini 多模态）提取内容，再自动交给 review 模式编译成带翻页条、公式、悬停解释和互动动画的离线复习书。
---

# Arch & Study HTML · 三模式交互精讲 SOP

> 目标：用最低的 Token 成本，把**陌生代码工程**、**课程复习资料 + 期末试卷**或**在线课程视频/播客**统一变成一套**一眼看懂、可逐章翻阅、悬停查解释/源码、抽象处配互动动画**的纯离线 HTML 学习套装。

## 三种模式选择

| 模式 | 触发输入 | 执行管线 | 悬停扫描范围 |
|---|---|---|---|
| **源码精讲 (`arch`)** | 工程目录 / `.c` `.h` `.ioc` / FreeRTOS | 查真实源码 → `00-系统总览` + `01~0N` → `enhance-arch-html.mjs --mode arch` | `code`, `pre.am-code .am-ln`（按需注入 VS Code Dark+ C 高亮） |
| **文档复习书 (`review`)** | 复习资料 / PDF / PPT / 期末试卷 | 核对页数与真题权重 → `00-全书目录与考点地图` + `01~0N` → `--mode review --nav` | 代码块 + 正文 `p, li, td, th, blockquote`（跳过 `<math>`，支持中文与符号术语） |
| **视频学习书 (`video`)** | B 站 / 小宇宙 / 抖音 / 小红书 / BV 号 / 短链 | 先读 `references/video-pipeline.md` 抓取字幕/转录/关键帧 → 再走 **`review` 模式**编译成交互复习书 | 同 `review` 模式（保留 `[MM:SS]` 时间戳定位） |

## 硬性原则
1. **先读真实材料，核对真实页数/转录，绝不编造**：
   - `arch` 模式：引脚、地址宏、结构体字段、函数签名、定时器触发源（`TRGO`/`CC`）必须核对源码与芯片头文件。
   - `review` 模式：考点权重与易错点必须来自用户提供的复习资料或期末试卷，按可信度分级（老师说明 > 本校往年卷 > 作业例题 > 同学笔记 > 课件目录）。优先写**可核验出处**（如 `出现 4/4 卷`、`2021A T2`），避免无依据喊「必考/稳考/估分」；AI 补充的直觉类比或自编题须标 **`[补充]`**。**若用户提到具体页数（如 30 页 PPT）或附件较大，务必用 `pdfinfo` / `pdftoppm` 核对真实页数与内容**，切勿因上下文截断漏读。
   - `video` 模式：必须先真实读取 `transcript.txt`、关键帧或 `gemini_notes.md`，详见 `references/video-pipeline.md` 与 `references/platforms.md`。
2. **先总览、再分章成书（零基础友好）**：目录结构统一为：
   - `<输出目录>/00-全书目录与考点地图.html`（或 `00-系统总览.html`）：纸张风 SVG 路线图，**单击任意方框直接跳转**对应 `01~0N` 子页；顶部带「从第 0 章开始阅读 →」，下方含历年真题命中矩阵与配套互动动画入口。
   - `<输出目录>/01-xxx.html ~ 0N-xxx.html`：使用 `answer-me-with-html` 的 `am.mjs`（`template: doc`, `theme: paper`）编译，省 Token 且自带右侧大纲。
   - **覆盖边界诚实声明**：若用户是零基础复习，在第 0 章末尾附上「**本书覆盖范围与学完待补清单**」，坦诚标明已覆盖内容、缺哪些画图/演练及建议的补齐方式。
   - **闭卷验收与一页 A4 速查（`review`/`video` 推荐）**：每章末尾可放 2–3 道 `<details class="self-quiz"><summary>自测题...</summary>...</details>` 折叠自测卡；考前可额外生成 `<输出目录>/99-考前一页A4速查.html`（含 `@media print` 排版，汇总全部公式、必写得分句与单位换算坑点，`--nav` 会自动跳过 `99-` 前缀）。需要隔天续学时可维护轻量 `复习进度.md`。
   - `<输出目录>/配套动画与图解/*.html`：所有专题动画/模拟器统一归档于此，**不要散落**在根目录。
3. **可点击内部 SVG 框图 + 深浅主题通吃的原理图**：
   - 每个子页开头放一个 `## 0X <模块/章节名>内部框图（点击方块看详情）`，内用标准 3 反引号 ```` ```svg ````（严禁 4 反引号或双反引号！）。
   - 每个方块用 `<a href="#panel-X">` 包裹，点击直接滚到下方对应章节。
   - **公式必配原理图（理工/硬件类铁律）**：零基础学习时，每个核心公式旁边尽量紧挨着一张**浅色纸张底卡 SVG 原理图**（`fill="#fffdf8" stroke="#d5c7b2"`），直观标出每个变量（如 $V_{\text{in}}, V_{OR}, A_e, C_{gs}$）对应哪根线或器件。
   - **SVG 字符与角标规范**：图内变量一律用 `<tspan>` 做真上下标与斜体变量（如 `<tspan font-style="italic">V</tspan><tspan dy="2.5" font-size="8">o</tspan><tspan dy="-2.5">`），不用扁平 ASCII（如 `Vs`、`iL`、`Vo*`）；符号用规范 `≈`、`−`、`·`，辅助小字号不低于 `10.2` 且加粗 `font-weight="600"`。
   - 时序图严格按**真实物理时间先后顺序**排布。
4. **数学公式必须用 LaTeX（Temml MathML），范围禁用双半角 `~`**：
   - `am.mjs` 原生内置 Temml，行内用 `$...$`、独立大公式用 `$$...$$`，渲染成教科书级真分式与上下标。
   - **Markdown 表格内绝不能直接写裸绝对值竖线 `|x|`**（会被切碎成多列！），一律改用 `\lvert x \rvert`。
   - **数字范围一律用 `–`（en-dash）**，绝不能在同一行出现两个半角波浪线 `~`（会被 GFM 解析成 `<del>` 删除线！）。
5. **抽象内容优先配互动动画**：
   - 硬件电路/信号（ADC 量化、运放偏置、分压、`TRGO`/`CC`）、算法/数据结构或抽象波形/公式，优先做**带滑块与实时数值变化的 SVG/Canvas 互动动画**。
   - 涉及运放时，默认只讲嵌入式软件必知 3 概念：**虚短、虚断、电压跟随器**。
6. **收尾一键跑后处理脚本**：
   运行本技能自带的 `scripts/enhance-arch-html.mjs`：
   - 仅当页面包含 `<code data-lang="c">` 时注入 VS Code Dark+ C 高亮；
   - **淡黄浮窗**：悬停 **750 ms（0.75 秒）** 紧贴目标词弹出、单击固定、按住标题栏可拖动、窗内虚线词支持继续下钻（`review` 模式下 `desc`/`trap`/`code` 内都支持下钻）；
   - 自动计算并写入精确 **CSP `sha256` 哈希白名单**；
   - `--nav` 自动注入书本式底部翻页条；
   - 可选：按 `links.json` 把配套动画直达按钮挂到指定 `#panel-X` 章节底部（新标签打开 `target="_blank"`）。

## 使用 `enhance-arch-html.mjs`

```bash
# 源码架构精讲（默认 arch 模式）
node "<本技能目录>/scripts/enhance-arch-html.mjs" \
  --dir "<输出目录，如 notes/xxx架构精讲>" \
  --mode arch \
  --symbols "<symbols.json 路径>" \
  [--links "<links.json 路径>"]

# 通用学习 / 期末复习 / 视频复习书模式
node "<本技能目录>/scripts/enhance-arch-html.mjs" \
  --dir "<输出目录，如 notes/xxx期末复习>" \
  --mode review \
  --symbols "<concepts.json 路径>" \
  --nav \
  [--toc "00-全书目录与考点地图.html"] \
  [--links "<links.json 路径>"]
```

### `symbols.json` / `concepts.json` 格式
```json
{
  "函数或知识点名": {
    "tag": "必考",
    "loc": "2024期末选择T3 · 8分 或 [05:32] 或 App/xxx.c:12-28",
    "desc": "一句大白话解释（可引用其他词条触发套娃下钻）",
    "trap": "可选：常见踩坑点或期末命题陷阱",
    "code": "可选：真实源码、宏展开、公式或典型例题"
  }
}
```
> 内置下划线与标签配色：`必考/核心/重点`（红实线）、`高频/常考`（琥珀虚线）、`易错/坑`（紫波浪线）。

### `links.json` 格式
```json
{
  "02-信号捕获链.html": [
    {
      "panel": "panel-G",
      "links": [["🎬 TRGO 与 CC 原理动画图解", "2026-12-24-TRGO与CC原理动画图解.html"]]
    }
  ]
}
```

## 校验清单（每次生成完必跑）
1. 校验内部 SVG 框图与电路图存在且无裸 `<code>svg &lt;svg` 报错。
2. 校验代码块无 `class=<span` 标签污染。
3. 校验无 `<del>` 删除线误触发（`DEL=false`）且表格无竖线错位。
4. 校验 MathML `<math>` / `<mfrac>` 正常渲染。
5. 校验注入的内联 `<script id="fn-peek-script">` 通过 `node --check` 且对应 `sha256-` 已写入 CSP `script-src`。
6. 校验 `links.json` 中引用的每一个 `./配套动画与图解/*.html` 文件真实存在。
7. 若开启 `--nav`，校验每章底部均含 `<nav class="book-nav">` 且**逐条核对链接文件真实存在（`TOTAL_BROKEN=0`）**；若曾删除/重命名旧草稿 HTML，必须重跑一次 `--nav`。
