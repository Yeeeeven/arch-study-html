# Arch & Study HTML（双模式交互精讲 · v1.3.0）

基于 [QingYunA/answer-me-with-html](https://github.com/QingYunA/answer-me-with-html)（`template: doc`, `theme: paper`）的 Antigravity 上层增强插件，同时支持：
- **`arch` 模式**：拆解陌生代码工程源码（STM32 / FreeRTOS / 外设与驱动分层 / Bootloader）。
- **`review` 模式**：把复习资料、PPT 和期末试卷做成**像书一样可逐章翻阅的零基础交互式教材**（带考点权重、真分式 MathML、SVG 电路/波形图、中文/符号术语悬停解释、易错栏与互动动画）。

> **前置依赖**：本仓库不包含 `answer-me-with-html` 源码，仅在编译 Markdown 时调用本机已安装的 `am.mjs`。使用前请先安装 [QingYunA/answer-me-with-html](https://github.com/QingYunA/answer-me-with-html)（需 Node.js 20+）。

## 核心特性
1. **书本式双层结构**：`00-全书目录与考点地图.html` + `01~0N` 独立精讲页 + **`--nav` 自动注入 `← 上一章 / 回目录 / 下一章 →` 翻页条**。
2. **可点击内部框图 & 电路图**：每章顶部自带纸张风内部 SVG 框图（单击方块跳 `#panel-X`）；高频画图考点配深浅主题通吃的浅色底卡 SVG 原理图/波形图（`<tspan>` 斜体变量与真上下标）。
3. **教科书级公式排版**：原生 Temml MathML 真分式与上下标，自动跳过 `<math>` 节点防悬停词库破坏公式结构；表格内防折行。
4. **抽象内容配动画**：硬件原理图（ADC、运放、分压、`TRGO`/`CC`）或抽象波形/算法，配带滑块与实时数值的互动动画，按 `links.json` 挂到章节底部。
5. **IDE 级悬停体验（`enhance-arch-html.mjs`）**：
   - 按需注入 VS Code Dark+ C 语言高亮；
   - 淡黄浮窗：**0.75 秒弹出 / 单击固定 / 标题栏拖动 / 窗内虚线词继续下钻**；
   - `review` 模式支持中文与符号术语匹配、正文扫描、`必考`/`高频`/`易错` 下划线配色与独立易错栏，无 `code` 字段自动隐藏代码框；
   - 自动去 UTF-8 BOM、防 `$&` 误替换、自动写入精确 CSP `sha256` 哈希白名单、自动检查 `DEL=` 删除线风险。

## CLI 用法
```bash
# 源码架构精讲（默认 arch）
node skills/arch-study-html/scripts/enhance-arch-html.mjs --dir <输出目录> --mode arch [--symbols <symbols.json>] [--links <links.json>]

# 通用学习 / 期末复习书本模式
node skills/arch-study-html/scripts/enhance-arch-html.mjs --dir <输出目录> --mode review --nav [--toc <00-目录.html>] [--symbols <concepts.json>] [--links <links.json>]
```
