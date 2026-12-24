# 平台支持矩阵、D 盘目录规范与 Gemini Token 估算

## 1. 支持平台与解析策略

| 平台 | 主解析路径 | 字幕与音频特性 | 登录与常见提示 |
| :--- | :--- | :--- | :--- |
| **B 站 (`bilibili.com`, `b23.tv`)** | 官方 Web API + `yt-dlp` 兜底 | 支持多 P（`?p=N`）精确提取；有公开 CC 字幕时秒取；DASH 最低码率 `.m4a` 通常仅数 MB~十几 MB | AI 字幕通常需登录态。可在用户同意后执行 `login-bili` 扫码保存 Cookie，**禁止自动偷读浏览器 Cookie 库** |
| **小宇宙 (`xiaoyuzhoufm.com`)** | HTML `__NEXT_DATA__` / `og:audio` 直链 | 优先提取 `shownotes.txt`；音频直链通常为 `.m4a`/`.mp3` | 仅在 `--subtitle-only` 时使用 Shownotes，常规模式下用 FunASR 转录完整语音 |
| **抖音 / 小红书 / 快手 / 西瓜视频 / 微博** | `yt-dlp`（支持短链重定向还原） | 优先清洗内嵌字幕，否则抽音频转 16k WAV 交给本地 FunASR | 抖音/小红书等短链易受风控或登录态影响，遇 `PLATFORM_BLOCKED` 须停下来交由用户浏览器操作 |
| **腾讯视频 / 优酷 / 爱奇艺 / AcFun / 知乎 / YouTube** | `yt-dlp`（含 `--ffmpeg-location`） | YouTube 多语言字幕完善（`zh-Hans`/`zh-CN`/`en`）；国内长视频站非 VIP 部分可直接取流，付费集无法绕过 | 若遇多音视频轨道，`fetch_video.py` 自动传入 `--ffmpeg-location` 合并或提取音轨 |

---

## 2. D 盘运行时目录规范（`CVS_HOME = D:\cn-video-summary`）

为避免占用系统 C 盘空间，所有大模型权重、虚拟环境与音视频缓存集中保存在 `D:\cn-video-summary\`：

```text
D:\cn-video-summary\
├── venv\               # Python 3.11 + CUDA PyTorch + FunASR + google-genai 独立环境
├── uv-cache\           # UV_CACHE_DIR 包下载缓存
├── models\             # MODELSCOPE_CACHE / HF_HOME / TORCH_HOME 模型权重（paraformer-zh, fsmn-vad, ct-punc）
├── cache\              # 持久化视频缓存，按规范化视频 ID 分目录存储
│   └── bili_BV1KSLc6XEEt_p9\
│       ├── meta.json         # 视频元数据、所用引擎、耗时统计
│       ├── transcript.txt    # 带 [MM:SS] 时间戳的完整转录稿
│       ├── frames.json       # 关键帧清单 [{index, t, sec, path}]
│       ├── frames\           # 去重后的 960p JPEG 关键帧
│       ├── gemini_notes.md   # 可选：Gemini API 生成的多模态笔记
│       └── gemini_usage.json # 可选：实际消耗 Token 统计
├── tmp\                # 临时下载与 16kHz WAV 中转目录（任务结束即自动清理）
└── secrets\
    └── bili_cookies.txt # Netscape 格式 B 站登录 Cookie（仅本地使用，脚本严禁输出其内容）
```

---

## 3. Gemini API Token 与计费参考（`gemini-4` / `gemini-3.5`）

当使用 `--engine gemini` 时，走的是用户自己的 `GEMINI_API_KEY`（Google AI Studio 计费/免费额度），**不扣减 Antigravity Pro 5 小时额度**：

| 采样档位 | 视频帧率 | 分辨率 | 输入 Token 速率 | 17 分钟（1020 秒）估算输入 |
| :--- | :--- | :--- | :--- | :--- |
| 默认静态采样 | `1 fps` | `low` / `medium` | 70（画面）+ 25（音频）= **95 tokens/s** | ~96,900 tokens |
| **推荐省流采样** | `0.5 fps` | `low` / `medium` | 35（画面）+ 25（音频）= **60 tokens/s** | **~61,200 tokens** |
| 纯音频模式 | `0` | `audio` | **25 tokens/s** | ~25,500 tokens |
| 高清读小字代码 | `1 fps` | `high` | 280（画面）+ 25（音频）= **305 tokens/s** | ~311,100 tokens |

- **`gemini-4-hydrogen`（Paid Tier）**：输入 `$1.50 / 1M tokens`，输出 `$7.50 / 1M tokens`（含思考 token）。按 `0.5 fps low` 跑 17 分钟视频，单次约 `$0.10`（Free Tier 免费，但按 Google 政策免费层数据可能用于产品改进）。
- **`gemini-3.5-flash-lite`（Paid Tier）**：输入 `$0.30 / 1M tokens`，输出 `$2.50 / 1M tokens`。同等 17 分钟视频单次仅约 `$0.02`。

---

## 4. 标准化错误码说明

| 错误码 | 含义 | 处理方式 |
| :--- | :--- | :--- |
| `BAD_INPUT` | 未能从文本中识别出合法 URL 或 BV 号 | 核对或补全视频链接 |
| `NEED_SETUP` | 缺少 `ffmpeg`、`yt-dlp`、`D:\cn-video-summary\venv` 或 `GEMINI_API_KEY` | 先跑 `doctor` 检查缺项并补装 / 配置 `.env` |
| `NEED_LOGIN` | 平台需要登录才可读取目标内容/AI字幕 | 在用户同意后运行 `login-bili` 扫码登录 |
| `PLATFORM_BLOCKED` | 触发验证码、滑块或 HTTP 412 风控 | **停止自动重试**，请用户在官方页面手动操作或下载本地文件 |
| `RATE_LIMITED` | HTTP 429 请求过快 | 暂停几分钟后再重试 |
| `NOT_FOUND` | 视频不存在、分 P 越界或无公开字幕 | 检查分 P 号或去掉 `--subtitle-only` 改走 FunASR |
| `UPSTREAM_BROKEN` | 站点接口变动或解析异常 | 运行 `uv tool upgrade yt-dlp` 升级解析器 |
