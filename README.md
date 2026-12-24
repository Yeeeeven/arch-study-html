# Arch & Study HTML（双模式交互精讲 · v1.3.0）

基于 [QingYunA/answer-me-with-html](https://github.com/QingYunA/answer-me-with-html)（`template: doc`, `theme: paper`）的 Antigravity 上层增强插件。

一套插件覆盖两种高频场景：
- **`arch` 模式（代码架构精讲）**：拆解陌生工程源码（STM32 / FreeRTOS / 外设驱动分层 / Bootloader）。
- **`review` 模式（零基础学习 / 期末复习书）**：把复习资料、PPT 和期末试卷做成**像书一样可逐章翻阅的离线交互教材**。

> **前置依赖**：本仓库不包含 `answer-me-with-html` 源码，仅在编译 Markdown 时调用本机已安装的 `am.mjs`。使用前请先安装 [QingYunA/answer-me-with-html](https://github.com/QingYunA/answer-me-with-html)（需 Node.js 20+）。

---

## 核心特性
- **书本式双层结构**：`00-全书目录与考点地图.html` + `01~0N` 独立精讲页 + **`--nav` 自动注入 `← 上一章 / 回目录 / 下一章 →` 翻页条**。
- **可点击内部框图 & 电路图**：每章顶部自带纸张风内部 SVG 框图（单击方块直跳 `#panel-X`）；高频画图考点配深浅主题通吃的浅色底卡 SVG 原理图/波形图（`<tspan>` 斜体变量与真上下标）。
- **教科书级公式排版**：原生 Temml MathML 真分式与上下标，自动跳过 `<math>` 节点防悬停词库破坏公式；表格内防折行。
- **IDE 级悬停浮窗（`enhance-arch-html.mjs`）**：
  - 按需注入 VS Code Dark+ C 语言高亮（仅含 `<code data-lang="c">` 时生效）；
  - 淡黄浮窗：**0.75 秒弹出 / 单击固定 / 标题栏拖动 / 窗内虚线词继续下钻**；
  - `review` 模式支持中文与符号术语匹配、正文扫描、`必考`/`高频`/`易错` 下划线配色与独立易错栏，无 `code` 字段自动隐藏代码框；
  - 自动去 UTF-8 BOM、防 `$&` 误替换、自动写入精确 CSP `sha256` 哈希白名单、自动检测 `DEL=` 删除线风险。

---

## 安装步骤

1. **安装前置编译器**（二选一，确保本机能找到 `am.mjs`）：
   - 按 [QingYunA/answer-me-with-html](https://github.com/QingYunA/answer-me-with-html) 官方说明安装；或克隆到本机目录。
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

---

## 生成目录结构

```text
<输出目录>/
├── 00-全书目录与考点地图.html      # 或 00-系统总览.html（单击卡片跳转章节）
├── 01-xxx.html ~ 0N-xxx.html       # am.mjs 编译的 doc 精讲页 + 悬停弹窗 + 翻页条
├── concepts.json                   # 或 symbols.json（悬停词库）
├── links.json                      # 动画按钮精确挂载配置（可选）
└── 配套动画与图解/
    └── *.html                      # 带滑块/实时数值的互动 SVG/Canvas 动画
```

---

## CLI 用法（`enhance-arch-html.mjs`）

```bash
# 源码架构精讲（默认 arch）
node skills/arch-study-html/scripts/enhance-arch-html.mjs \
  --dir <输出目录> \
  --mode arch \
  [--symbols <symbols.json>] \
  [--links <links.json>]

# 通用学习 / 期末复习书本模式
node skills/arch-study-html/scripts/enhance-arch-html.mjs \
  --dir <输出目录> \
  --mode review \
  --nav \
  [--toc 00-全书目录与考点地图.html] \
  [--symbols <concepts.json>] \
  [--links <links.json>]
```

---

## 配置文件速查

### `concepts.json` / `symbols.json`（所有字段按需选填）
```json
{
  "函数或知识点名": {
    "tag": "必考",
    "loc": "2024期末 T2 · 6分 或 App/xxx.c:12-28",
    "desc": "一句大白话解释（可引用其他词条触发窗内套娃下钻）",
    "trap": "可选：常见踩坑点或期末命题陷阱",
    "code": "可选：真实源码、宏展开或例题（为空时自动隐藏代码框）"
  }
}
```
> 内置配色：`必考/核心/重点`（红实线）、`高频/常考`（琥珀虚线）、`易错/坑`（紫波浪线）。

### `links.json`（将互动动画按钮挂到指定 `#panel-X` 章节底部）
```json
{
  "02-第1章-非隔离拓扑与伏秒平衡.html": [
    {
      "panel": "panel-C",
      "links": [
        ["🎬 Buck / Boost / Buck-Boost 互动模拟器", "01-Buck_Boost_占空比与电感电流动画.html"]
      ]
    }
  ]
}
```

---

## License

[MIT](./LICENSE)
