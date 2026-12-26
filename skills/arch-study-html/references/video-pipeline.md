# Video Pipeline · 视频/播客 3 级抓取流水线

> 当用户发来 B 站、小宇宙、抖音、小红书、YouTube 等音视频链接、BV 号或短链（`b23.tv`, `v.douyin.com`, `xhslink.com`）时，先按本流程提取带 `[MM:SS]` 时间戳的转录文本与关键帧，再交回 `SKILL.md` 的 **`review` 模式**编译成交互式复习书 HTML。

## 运行环境约定
- Python 解释器优先使用环境变量 `CVS_HOME` 或本机 `D:\cn-video-summary\venv\Scripts\python.exe`（保洁 C 盘，所有模型/缓存/临时文件均落在 D 盘）。
- 脚本路径：`<本技能目录>/scripts/fetch_video.py`

## 核心红线
1. **禁止脑补内容**：只有在真实读取到 `transcript.txt`、关键帧图片或 `gemini_notes.md` 之后才能整理知识点，尽量保留 `[MM:SS]` 时间戳定位。
2. **禁止对音视频文件调用 `read_file`**：仅可读取文本/Markdown 与关键帧图片（`.jpg`/`.png`/`.webp`）。
3. **凭据与隐私**：绝不主动读取浏览器 Cookie 数据库；B 站登录仅在用户同意后用 `login-bili` 扫码完成；绝不回显 Cookie 或 `GEMINI_API_KEY`。
4. **反爬合规**：遇到验证码、滑块、VIP 付费锁、风控拦截（`PLATFORM_BLOCKED`）立即停止并提示用户自行处理。

## 三级处理管线
1. **Tier 1 · 字幕直取**（秒级、零算力）：B 站 CC/AI 字幕或其他平台 `yt-dlp` 字幕。
2. **Tier 2 · 本地免费 GPU 兜底**（`FunASR` + `ffmpeg`）：最低码率音频 → 16kHz 单声道 WAV → GPU 转录 `transcript.txt`；加 `--visual` 可提取去重关键帧截图（`frames/*.jpg` + `frames.json`）。
3. **Tier 3 · 可选 Gemini 多模态精读**（`--engine gemini`）：先 `estimate` 预估 Token 与费用，经用户确认后再执行。

## 常用命令
```powershell
# $PY = "D:\cn-video-summary\venv\Scripts\python.exe"
# $FETCH = "<本技能目录>\scripts\fetch_video.py"

# 环境体检
& $PY $FETCH doctor

# 普通讲座 / 播客
& $PY $FETCH fetch "<视频链接>"

# 理工科 / 代码 / 电路 / PPT 课程（强推荐提取关键帧）
& $PY $FETCH fetch "<视频链接>" --visual

# 仅提取字幕 / 强制刷新 / 重抽关键帧
& $PY $FETCH fetch "<视频链接>" --subtitle-only
& $PY $FETCH fetch "<视频链接>" --refresh
& $PY $FETCH fetch "<视频链接>" --refresh-visual --max-gap 60

# Gemini 多模态（先估算）
& $PY $FETCH estimate "<视频链接>"
& $PY $FETCH fetch "<视频链接>" --engine gemini --fps 0.5 --resolution low

# B 站扫码登录与缓存管理
& $PY $FETCH login-bili --timeout 180
& $PY $FETCH bili-status
& $PY $FETCH cache list
& $PY $FETCH cache prune --max-mb 1024 --days 30
```

## 与 `review` 模式的无缝衔接
1. 解析 `fetch_video.py` 返回的 JSON，拿到 `transcript_path` 与 `frames_manifest_path`。
2. **多 P 字幕真伪校验（必做）**：抓完字幕后必须抽查首尾内容与总时长；若遇 B 站 AI 字幕串台或垃圾广告，立即改用本地 GPU `transcribe.py`（`FunASR`）重转真音频。
3. **优先直接嵌入 1080p 原片关键帧**：凡涉及原理图、电路图、芯片手册波形/时序表、PPT 板书，默认优先抽取高清原片帧（可跑 `--visual`，或按 `[MM:SS]` 用 `yt-dlp -g` + `ffmpeg -ss ... -q:v 2` 直截 1080p 帧；若 Cookie 异常可无 Cookie 直拉公开流），通过 `am.mjs` 自动 base64 内嵌进离线 HTML。**严禁用简化 SVG 方块替代视频里现成的清晰原理图**；手绘 SVG 仅用于章节顶部 `## A` 可点击导航框图与互动模拟器。
4. 关键帧 `frame_count <= 8` 时主对话直接 `read_file`；若 `> 8` 则派发子代理批量读图并返回纯文字 + `[MM:SS]` 对应关系。
5. **不要只吐一篇干巴巴的 Markdown 总结**：把真实转录 + 高清关键帧拆成 `00-全书目录与考点地图.html` + `01~0N` 交互式 `doc` 页面（带 Temml MathML 真分式、`concepts.json` 0.75s 悬停解释、`steps` 图+代码联动步进器、`ask` 页内点选抽测、互动动画、`--nav` 翻页条），并配套 **`98-全模块蓝图速查墙.html`**（`sheet` + `blueprint`）、**`99-考前一页A4速查.html/.pdf`**；难点章节可额外用 `am video --theme 3b1b` 配合 D 盘 venv 的 `edge-tts`（`zh-CN-YunxiNeural` + 重试）+ `ffmpeg` 生成带章节条跳转的讲解短视频及可选 `--mp4`。
