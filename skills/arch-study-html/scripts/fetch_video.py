#!/usr/bin/env python3
"""
cn-video-summary main orchestrator.
Tier 1: Instant subtitles (Bilibili CC/AI + yt-dlp subtitles)
Tier 2: Free local FunASR GPU ASR (RTX 4070 / CUDA) + optional ffmpeg/imagehash keyframes
Tier 3: Optional user-owned GEMINI_API_KEY multimodal analysis (--engine gemini)
All caches, venv, models, and temp media default to D:\\cn-video-summary (CVS_HOME).
"""

from __future__ import annotations

import argparse
import hashlib
import html
import http.cookiejar
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import bili_login  # noqa: E402

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
SHORT_LINK_DOMAINS = {
    "b23.tv",
    "bili2233.cn",
    "v.douyin.com",
    "xhslink.com",
    "v.kuaishou.com",
    "t.cn",
}
WORK_DIR_PREFIX = "cn_video_summary_"


def get_runtime_root() -> Path:
    root = Path(os.environ.get("CVS_HOME", r"D:\cn-video-summary"))
    for sub in ("cache", "tmp", "secrets", "models"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def configure_model_env(runtime_root: Path) -> None:
    bin_dir = runtime_root / "bin"
    if bin_dir.is_dir():
        os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
    models_dir = runtime_root / "models"
    os.environ.setdefault("MODELSCOPE_CACHE", str(models_dir / "modelscope"))
    os.environ.setdefault("HF_HOME", str(models_dir / "hf"))
    os.environ.setdefault("TORCH_HOME", str(models_dir / "torch"))


def print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def fail(
    error_code: str,
    message: str,
    next_step: str,
    *,
    platform: str = "unknown",
    url: str = "",
    exit_code: int = 1,
) -> None:
    print_json(
        {
            "ok": False,
            "platform": platform,
            "url": url,
            "error_code": error_code,
            "message": message,
            "next_step": next_step,
        }
    )
    sys.exit(exit_code)


def run_cmd(cmd: list[str], timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def find_yt_dlp() -> str | None:
    found = shutil.which("yt-dlp")
    if found:
        return found
    candidates = [
        Path.home() / ".local" / "bin" / "yt-dlp.exe",
        Path.home() / ".local" / "bin" / "yt-dlp",
        Path(sys.executable).parent / "yt-dlp.exe",
        Path(sys.executable).parent / "yt-dlp",
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def find_ffmpeg() -> str | None:
    runtime_bin = get_runtime_root() / "bin" / "ffmpeg.exe"
    if runtime_bin.is_file():
        return str(runtime_bin)
    found = shutil.which("ffmpeg")
    if found:
        return found
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    candidates = [
        local_app / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe",
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    winget_pkgs = local_app / "Microsoft" / "WinGet" / "Packages"
    if winget_pkgs.is_dir():
        for pkg in winget_pkgs.glob("Gyan.FFmpeg*"):
            for exe in pkg.rglob("ffmpeg.exe"):
                if exe.is_file():
                    return str(exe)
    try:
        import imageio_ffmpeg  # type: ignore

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:
        pass
    return None


def find_ffprobe(ffmpeg_bin: str | None = None) -> str | None:
    runtime_probe = get_runtime_root() / "bin" / "ffprobe.exe"
    if runtime_probe.is_file():
        return str(runtime_probe)
    found = shutil.which("ffprobe")
    if found:
        return found
    if ffmpeg_bin:
        sibling = Path(ffmpeg_bin).with_name("ffprobe.exe")
        if sibling.is_file():
            return str(sibling)
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    link = local_app / "Microsoft" / "WinGet" / "Links" / "ffprobe.exe"
    if link.is_file():
        return str(link)
    return None


def has_gemini_key() -> bool:
    try:
        from dotenv import dotenv_values  # type: ignore

        env_path = Path.home() / ".env"
        if env_path.is_file():
            vals = dotenv_values(env_path)
            if vals.get("GEMINI_API_KEY") or vals.get("GOOGLE_API_KEY"):
                return True
    except Exception:
        pass
    return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))


def make_bili_opener(cookie_file: Path) -> tuple[urllib.request.OpenerDirector, bool]:
    if cookie_file.is_file():
        jar = http.cookiejar.MozillaCookieJar(str(cookie_file))
        try:
            jar.load(ignore_discard=True, ignore_expires=True)
            return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar)), True
        except Exception:
            pass
    return urllib.request.build_opener(), False


def http_get_bytes(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
    opener: urllib.request.OpenerDirector | None = None,
) -> tuple[bytes, str]:
    req_headers = {"User-Agent": DEFAULT_UA}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    if opener is not None:
        with opener.open(req, timeout=timeout) as resp:
            return resp.read(), resp.geturl()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(), resp.geturl()


def http_get_json(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
    opener: urllib.request.OpenerDirector | None = None,
) -> dict[str, Any]:
    raw, _ = http_get_bytes(url, headers=headers, timeout=timeout, opener=opener)
    return json.loads(raw.decode("utf-8", errors="replace"))


def download_file(
    url: str,
    dest: Path,
    headers: dict[str, str] | None = None,
    timeout: int = 180,
    opener: urllib.request.OpenerDirector | None = None,
) -> int:
    req_headers = {"User-Agent": DEFAULT_UA}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    total = 0
    ctx = opener.open(req, timeout=timeout) if opener is not None else urllib.request.urlopen(req, timeout=timeout)
    with ctx as resp, open(dest, "wb") as f:
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            total += len(chunk)
    return total


def extract_url_from_text(raw_input: str) -> str | None:
    text = raw_input.strip()
    match = re.search(r"https?://[^\s<>\"'\]）】」》]+", text)
    if match:
        return match.group(0).rstrip(".,;:!?，。；：！？、）】」》\"'")
    bv_match = re.search(r"\b(BV[0-9A-Za-z]{10})\b", text)
    if bv_match:
        return f"https://www.bilibili.com/video/{bv_match.group(1)}"
    return None


def is_short_link(host: str) -> bool:
    host = host.lower().split(":")[0]
    return any(host == d or host.endswith("." + d) for d in SHORT_LINK_DOMAINS)


def resolve_redirects(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if not is_short_link(parsed.netloc):
        return url
    try:
        req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_UA})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.geturl() or url
    except Exception:
        return url


def detect_platform(url: str) -> str:
    host = urllib.parse.urlparse(url).netloc.lower()
    mapping = [
        (("bilibili.com", "b23.tv", "bili2233.cn"), "bilibili"),
        (("xiaoyuzhoufm.com",), "xiaoyuzhou"),
        (("douyin.com", "iesdouyin.com"), "douyin"),
        (("xiaohongshu.com", "xhslink.com"), "xiaohongshu"),
        (("kuaishou.com",), "kuaishou"),
        (("ixigua.com",), "ixigua"),
        (("weibo.com", "weibo.cn"), "weibo"),
        (("v.qq.com",), "qq"),
        (("youku.com",), "youku"),
        (("iqiyi.com",), "iqiyi"),
        (("acfun.cn",), "acfun"),
        (("zhihu.com",), "zhihu"),
        (("youtube.com", "youtu.be"), "youtube"),
    ]
    for domains, name in mapping:
        if any(host == d or host.endswith("." + d) for d in domains):
            return name
    return "generic"


def format_mmss(seconds: float) -> str:
    total_sec = max(0, int(seconds))
    mins, secs = divmod(total_sec, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def compute_cache_key(url: str, platform: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if platform == "bilibili":
        bv_match = re.search(r"/(BV[0-9A-Za-z]{10})", parsed.path)
        av_match = re.search(r"/av(\d+)", parsed.path, re.IGNORECASE)
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            target_p = max(1, int(qs.get("p", ["1"])[0]))
        except ValueError:
            target_p = 1
        if bv_match:
            return f"bili_{bv_match.group(1)}_p{target_p}"
        if av_match:
            return f"bili_av{av_match.group(1)}_p{target_p}"
    # Strip volatile tracking query parameters like vd_source, spm_id_from
    qs = urllib.parse.parse_qs(parsed.query)
    filtered_qs = {
        k: v
        for k, v in qs.items()
        if k not in {"vd_source", "spm_id_from", "from_spmid", "share_source", "share_medium", "utm_source"}
    }
    canon = urllib.parse.urlunparse(
        (
            parsed.scheme,
            parsed.netloc.lower(),
            parsed.path.rstrip("/"),
            "",
            urllib.parse.urlencode(sorted(filtered_qs.items()), doseq=True),
            "",
        )
    )
    digest = hashlib.sha1(canon.encode("utf-8")).hexdigest()[:12]
    return f"{platform}_{digest}"


def dir_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return round(total / (1024 * 1024), 2)


def disk_free_gb(drive_path: str) -> float | None:
    try:
        usage = shutil.disk_usage(drive_path)
        return round(usage.free / (1024**3), 2)
    except Exception:
        return None


def strip_html_tags(raw_html: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.IGNORECASE)
    text = re.sub(r"</p\s*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def classify_ytdlp_error(stderr_text: str) -> tuple[str, str]:
    lower = stderr_text.lower()
    if any(k in lower for k in ("fresh cookies", "sign in", "login", "cookies are needed", "需要登录")) or (
        "登录" in stderr_text
    ):
        return (
            "NEED_LOGIN",
            "该平台当前内容需要登录 Cookie。B 站可使用 `login-bili` 扫码登录；其他站点仅在用户明确同意后使用 `--cookies-from-browser`。",
        )
    if any(k in lower for k in ("captcha", "verify", "http error 412", "blocked", "verification")) or (
        "风控" in stderr_text or "验证码" in stderr_text
    ):
        return (
            "PLATFORM_BLOCKED",
            "触发了平台风控或验证码验证。请让用户在官方网页或 App 自行确认或改用本地视频文件，切勿绕过验证。",
        )
    if any(k in lower for k in ("429", "too many requests", "rate limit")):
        return ("RATE_LIMITED", "请求频率受限，请稍后再试，不要短时间内连续重试。")
    if any(k in lower for k in ("404", "not found", "unavailable", "deleted", "private video")) or (
        "已删除" in stderr_text or "不存在" in stderr_text
    ):
        return ("NOT_FOUND", "视频不存在、已被删除或设为私密，请核对链接。")
    return ("UPSTREAM_BROKEN", "上游解析暂时失败，请检查链接是否有效，或运行 `uv tool upgrade yt-dlp` 更新解析器。")


def clean_subtitle_file(sub_path: Path) -> str:
    raw = sub_path.read_text(encoding="utf-8", errors="replace")
    suffix = sub_path.suffix.lower()

    if suffix == ".json3":
        try:
            data = json.loads(raw)
            lines: list[str] = []
            for ev in data.get("events", []):
                segs = ev.get("segs") or []
                txt = "".join((s.get("utf8") or "") for s in segs).strip()
                if txt and txt != "\n":
                    ts = format_mmss((ev.get("tStartMs") or 0) / 1000.0)
                    lines.append(f"[{ts}] {txt}")
            if lines:
                return "\n".join(lines)
        except Exception:
            pass

    lines_out: list[str] = []
    seen_last = ""
    current_ts = ""
    ts_pattern = re.compile(r"(\d{1,2}:)?\d{2}:\d{2}[.,]\d{3}\s*-->\s*(\d{1,2}:)?\d{2}:\d{2}[.,]\d{3}")

    for line in raw.splitlines():
        s = line.strip()
        if not s or s.upper().startswith("WEBVTT") or s.startswith(("Kind:", "Language:")) or s.isdigit():
            continue
        if ts_pattern.match(s):
            current_ts = s.split("-->")[0].strip().replace(",", ".").split(".")[0]
            continue
        cleaned = html.unescape(re.sub(r"<[^>]+>", "", s)).strip()
        if not cleaned or cleaned == seen_last:
            continue
        seen_last = cleaned
        lines_out.append(f"[{current_ts}] {cleaned}" if current_ts else cleaned)

    return "\n".join(lines_out)


def pick_best_sub_lang(info: dict[str, Any]) -> str | None:
    preferred = ["zh-Hans", "zh-CN", "zh-TW", "zh", "ai-zh", "zh-HK", "en", "en-US"]
    subs = info.get("subtitles") or {}
    auto_subs = info.get("automatic_captions") or {}
    all_langs = list(subs.keys()) + [k for k in auto_subs.keys() if k not in subs]
    if not all_langs:
        return None
    for p in preferred:
        for lang in all_langs:
            if lang.lower() == p.lower():
                return lang
    for lang in all_langs:
        if lang.lower().startswith("zh"):
            return lang
    for lang in all_langs:
        if lang.lower().startswith("en"):
            return lang
    return None


def convert_to_16k_wav(ffmpeg_bin: str, input_media: Path, wav_out: Path) -> None:
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(input_media),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(wav_out),
    ]
    proc = run_cmd(cmd, timeout=240)
    if proc.returncode != 0 or not wav_out.is_file() or wav_out.stat().st_size == 0:
        raise RuntimeError(f"ffmpeg 转换 16kHz WAV 失败: {proc.stderr[-500:]}")


def run_funasr_transcribe(wav_path: Path, transcript_out: Path, runtime_root: Path) -> dict[str, Any]:
    configure_model_env(runtime_root)
    cmd = [sys.executable, str(SCRIPTS_DIR / "transcribe.py"), str(wav_path), "--output", str(transcript_out)]
    proc = run_cmd(cmd, timeout=600)
    if proc.returncode != 0:
        raise RuntimeError(f"FunASR 转录失败: {proc.stderr[-800:] or proc.stdout[-800:]}")
    return json.loads(proc.stdout)


def run_keyframes_extract(
    video_path: Path,
    frames_dir: Path,
    manifest_path: Path,
    ffmpeg_bin: str,
    ffprobe_bin: str | None,
    max_frames: int,
    max_gap: float = 75.0,
) -> dict[str, Any]:
    cmd = [
        sys.executable,
        str(SCRIPTS_DIR / "keyframes.py"),
        str(video_path),
        "--output-dir",
        str(frames_dir),
        "--manifest",
        str(manifest_path),
        "--ffmpeg",
        ffmpeg_bin,
        "--max",
        str(max_frames),
        "--max-gap",
        str(max_gap),
    ]
    if ffprobe_bin:
        cmd.extend(["--ffprobe", ffprobe_bin])
    proc = run_cmd(cmd, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"关键帧提取失败: {proc.stderr[-800:] or proc.stdout[-800:]}")
    return json.loads(proc.stdout)


def run_gemini_analyze(
    media_path: Path,
    notes_out: Path,
    usage_out: Path,
    *,
    mode: str,
    model: str,
    fps: float,
    resolution: str,
    title: str,
) -> dict[str, Any]:
    cmd = [
        sys.executable,
        str(SCRIPTS_DIR / "gemini_analyze.py"),
        str(media_path),
        "--output",
        str(notes_out),
        "--usage-output",
        str(usage_out),
        "--mode",
        mode,
        "--model",
        model,
        "--fps",
        str(fps),
        "--resolution",
        resolution,
        "--title",
        title,
    ]
    proc = run_cmd(cmd, timeout=600)
    try:
        parsed = json.loads(proc.stdout)
    except Exception:
        parsed = {"ok": False, "error_code": "GEMINI_API_ERROR", "message": proc.stderr[-800:] or proc.stdout[-800:]}
    if proc.returncode != 0 or not parsed.get("ok"):
        code = parsed.get("error_code", "GEMINI_API_ERROR")
        msg = parsed.get("message", "Gemini API 调用失败")
        hint = parsed.get("setup_hint", "请检查 GEMINI_API_KEY 或网络，或改用默认免费本地 FunASR。")
        fail(code, msg, hint, platform="gemini", url="")
    return parsed


def bili_parse_target(url: str) -> tuple[str, int, str] | None:
    parsed = urllib.parse.urlparse(url)
    if "/bangumi/" in parsed.path.lower():
        return None
    bv_match = re.search(r"/(BV[0-9A-Za-z]{10})", parsed.path)
    av_match = re.search(r"/av(\d+)", parsed.path, re.IGNORECASE)
    if not bv_match and not av_match:
        return None
    qs = urllib.parse.parse_qs(parsed.query)
    try:
        target_p = max(1, int(qs.get("p", ["1"])[0]))
    except ValueError:
        target_p = 1
    if bv_match:
        bvid = bv_match.group(1)
        return f"bvid={bvid}", target_p, f"https://www.bilibili.com/video/{bvid}?p={target_p}"
    aid = av_match.group(1)  # type: ignore[union-attr]
    return f"aid={aid}", target_p, f"https://www.bilibili.com/video/av{aid}?p={target_p}"


def bili_get_info(
    url: str,
    opener: urllib.request.OpenerDirector,
    warnings: list[str],
) -> dict[str, Any] | None:
    parsed = bili_parse_target(url)
    if not parsed:
        return None
    id_query, target_p, referer = parsed
    bili_headers = {"Referer": referer}
    try:
        view_data = http_get_json(
            f"https://api.bilibili.com/x/web-interface/view?{id_query}",
            headers=bili_headers,
            timeout=15,
            opener=opener,
        )
    except Exception as exc:
        warnings.append(f"B站元数据接口异常，尝试降级 yt-dlp：{exc}")
        return None

    code = view_data.get("code")
    if code in (-404, 62002):
        fail("NOT_FOUND", f"B 站视频不存在或已下架（code={code}）。", "请核对视频链接或 BV 号是否正确。", platform="bilibili", url=url)
    if code != 0:
        warnings.append(f"B站元数据返回非0状态({code})，尝试降级 yt-dlp。")
        return None

    data = view_data.get("data", {})
    pages = data.get("pages") or []
    if not pages:
        return None
    target_page = next((p for p in pages if p.get("page") == target_p), None)
    if not target_page:
        fail("NOT_FOUND", f"视频共有 {len(pages)} 个分P，未找到第 {target_p} P。", "请检查链接中的 p= 参数。", platform="bilibili", url=url)

    bvid_real = data.get("bvid") or ""
    if bvid_real:
        id_query = f"bvid={bvid_real}"

    return {
        "id_query": id_query,
        "cid": target_page["cid"],
        "referer": referer,
        "metadata": {
            "title": data.get("title", ""),
            "part_title": target_page.get("part", ""),
            "page": target_p,
            "total_pages": len(pages),
            "author": (data.get("owner") or {}).get("name", ""),
            "duration_sec": int(target_page.get("duration") or 0),
            "description": (data.get("desc") or "").strip(),
        },
    }


def bili_try_subtitle(
    bili_info: dict[str, Any],
    opener: urllib.request.OpenerDirector,
    warnings: list[str],
) -> list[str] | None:
    headers = {"Referer": bili_info["referer"]}
    try:
        player_v2 = http_get_json(
            f"https://api.bilibili.com/x/player/v2?{bili_info['id_query']}&cid={bili_info['cid']}",
            headers=headers,
            timeout=15,
            opener=opener,
        )
        subs = ((player_v2.get("data") or {}).get("subtitle") or {}).get("subtitles") or []
        if not subs:
            return None
        chosen = next((s for s in subs if "zh" in (s.get("lan") or "").lower()), subs[0])
        sub_url = chosen.get("subtitle_url", "")
        if sub_url.startswith("//"):
            sub_url = "https:" + sub_url
        if not sub_url:
            return None
        sub_json = http_get_json(sub_url, headers=headers, timeout=15, opener=opener)
        body = sub_json.get("body") or []
        lines = [
            f"[{format_mmss(item.get('from', 0))}] {(item.get('content') or '').strip()}"
            for item in body
            if (item.get("content") or "").strip()
        ]
        return lines or None
    except Exception as exc:
        warnings.append(f"拉取 B 站字幕失败，继续音频转录：{exc}")
        return None


def bili_download_audio(
    bili_info: dict[str, Any],
    dest: Path,
    opener: urllib.request.OpenerDirector,
) -> bool:
    headers = {"Referer": bili_info["referer"]}
    play_url = f"https://api.bilibili.com/x/player/playurl?{bili_info['id_query']}&cid={bili_info['cid']}&qn=16&fnval=16&fourk=0"
    play_data = http_get_json(play_url, headers=headers, timeout=15, opener=opener)
    dash = (play_data.get("data") or {}).get("dash") or {}
    audios = dash.get("audio") or []
    if play_data.get("code") == 0 and audios:
        audios_sorted = sorted(audios, key=lambda x: x.get("bandwidth", 0))
        audio_url = audios_sorted[0].get("baseUrl") or audios_sorted[0].get("base_url")
        if audio_url:
            download_file(audio_url, dest, headers=headers, timeout=240, opener=opener)
            return dest.is_file() and dest.stat().st_size > 0
    return False


def bili_download_video(
    bili_info: dict[str, Any],
    dest: Path,
    opener: urllib.request.OpenerDirector,
    ffmpeg_bin: str | None,
    *,
    need_audio: bool,
    warnings: list[str],
    prefer_hd: bool = False,
) -> bool:
    headers = {"Referer": bili_info["referer"]}
    if prefer_hd:
        # Prefer DASH HD AVC/MP4 stream (up to 1080p) for sharp text/code keyframes
        try:
            play_url = f"https://api.bilibili.com/x/player/playurl?{bili_info['id_query']}&cid={bili_info['cid']}&qn=80&fnval=16&fourk=0"
            play_data = http_get_json(play_url, headers=headers, timeout=15, opener=opener)
            dash = (play_data.get("data") or {}).get("dash") or {}
            videos = dash.get("video") or []
            audios = dash.get("audio") or []
            if play_data.get("code") == 0 and videos:
                avc_videos = [v for v in videos if "avc" in (v.get("codecs") or "").lower()] or videos
                le_1080 = [v for v in avc_videos if (v.get("height") or 0) <= 1080]
                if le_1080:
                    vid = sorted(le_1080, key=lambda x: (x.get("height", 0), x.get("bandwidth", 0)), reverse=True)[0]
                else:
                    vid = sorted(avc_videos, key=lambda x: (x.get("height", 9999), x.get("bandwidth", 99999999)))[0]
                vid_url = vid.get("baseUrl") or vid.get("base_url")
                if vid_url:
                    tmp_v = dest.with_name("dash_v.m4s")
                    download_file(vid_url, tmp_v, headers=headers, timeout=240, opener=opener)
                    if not need_audio or not audios or not ffmpeg_bin:
                        tmp_v.replace(dest)
                        return True
                    aud = sorted(audios, key=lambda x: x.get("bandwidth", 0))[0]
                    aud_url = aud.get("baseUrl") or aud.get("base_url")
                    if not aud_url:
                        tmp_v.replace(dest)
                        return True
                    tmp_a = dest.with_name("dash_a.m4a")
                    download_file(aud_url, tmp_a, headers=headers, timeout=240, opener=opener)
                    proc = run_cmd([ffmpeg_bin, "-y", "-i", str(tmp_v), "-i", str(tmp_a), "-c", "copy", str(dest)], timeout=180)
                    tmp_v.unlink(missing_ok=True)
                    tmp_a.unlink(missing_ok=True)
                    if proc.returncode == 0 and dest.is_file() and dest.stat().st_size > 0:
                        return True
        except Exception as exc:
            warnings.append(f"B站高清DASH下载失败，尝试合流直链：{exc}")

        try:
            play_url = f"https://api.bilibili.com/x/player/playurl?{bili_info['id_query']}&cid={bili_info['cid']}&qn=80&fnval=1&fourk=0"
            play_data = http_get_json(play_url, headers=headers, timeout=15, opener=opener)
            durl = (play_data.get("data") or {}).get("durl") or []
            if play_data.get("code") == 0 and durl and durl[0].get("url"):
                download_file(durl[0]["url"], dest, headers=headers, timeout=180, opener=opener)
                if dest.is_file() and dest.stat().st_size > 0:
                    return True
        except Exception as exc:
            warnings.append(f"B站高清合流直链下载失败：{exc}")
        return False

    # Try progressive MP4 (qn=32 ~480p, fnval=1) first
    try:
        play_url = f"https://api.bilibili.com/x/player/playurl?{bili_info['id_query']}&cid={bili_info['cid']}&qn=32&fnval=1&fourk=0"
        play_data = http_get_json(play_url, headers=headers, timeout=15, opener=opener)
        durl = (play_data.get("data") or {}).get("durl") or []
        if play_data.get("code") == 0 and durl and durl[0].get("url"):
            download_file(durl[0]["url"], dest, headers=headers, timeout=180, opener=opener)
            if dest.is_file() and dest.stat().st_size > 0:
                return True
    except Exception as exc:
        warnings.append(f"B站合流直链下载失败，改用 DASH 分流拼接：{exc}")

    # Fallback to DASH lowest-res video (+ audio if needed) and mux with ffmpeg
    play_url = f"https://api.bilibili.com/x/player/playurl?{bili_info['id_query']}&cid={bili_info['cid']}&qn=32&fnval=16&fourk=0"
    play_data = http_get_json(play_url, headers=headers, timeout=15, opener=opener)
    dash = (play_data.get("data") or {}).get("dash") or {}
    videos = dash.get("video") or []
    audios = dash.get("audio") or []
    if play_data.get("code") != 0 or not videos:
        return False
    # Pick smallest AVC/MP4 video stream for speed & compatibility
    avc_videos = [v for v in videos if "avc" in (v.get("codecs") or "").lower()] or videos
    vid = sorted(avc_videos, key=lambda x: (x.get("height", 9999), x.get("bandwidth", 99999999)))[0]
    vid_url = vid.get("baseUrl") or vid.get("base_url")
    if not vid_url:
        return False

    tmp_v = dest.with_name("dash_v.m4s")
    download_file(vid_url, tmp_v, headers=headers, timeout=240, opener=opener)
    if not need_audio or not audios or not ffmpeg_bin:
        tmp_v.replace(dest)
        return True

    aud = sorted(audios, key=lambda x: x.get("bandwidth", 0))[0]
    aud_url = aud.get("baseUrl") or aud.get("base_url")
    if not aud_url:
        tmp_v.replace(dest)
        return True
    tmp_a = dest.with_name("dash_a.m4a")
    download_file(aud_url, tmp_a, headers=headers, timeout=240, opener=opener)
    proc = run_cmd([ffmpeg_bin, "-y", "-i", str(tmp_v), "-i", str(tmp_a), "-c", "copy", str(dest)], timeout=180)
    tmp_v.unlink(missing_ok=True)
    tmp_a.unlink(missing_ok=True)
    return proc.returncode == 0 and dest.is_file() and dest.stat().st_size > 0


def parse_xiaoyuzhou_page(url: str, warnings: list[str]) -> dict[str, Any] | None:
    try:
        raw_bytes, final_url = http_get_bytes(url, timeout=15)
        page_html = raw_bytes.decode("utf-8", errors="replace")
    except Exception as exc:
        warnings.append(f"小宇宙页面请求失败，尝试降级 yt-dlp：{exc}")
        return None

    title = author = description = shownotes = audio_url = ""
    duration_sec = 0
    m = re.search(r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', page_html, re.DOTALL | re.IGNORECASE)
    if m:
        try:
            next_json = json.loads(m.group(1))
            ep = ((next_json.get("props") or {}).get("pageProps") or {}).get("episode") or {}
            if ep:
                title = ep.get("title", "")
                duration_sec = int(ep.get("duration") or 0)
                shownotes = strip_html_tags(ep.get("shownotes") or ep.get("description") or "")
                description = (ep.get("description") or "").strip()
                podcast = ep.get("podcast") or {}
                author = podcast.get("title", "") or podcast.get("author", "")
                audio_url = (ep.get("enclosure") or {}).get("url") or ""
        except Exception:
            pass

    if not audio_url:
        m_a = re.search(r'<meta[^>]+property=["\']og:audio["\'][^>]+content=["\']([^"\']+)["\']', page_html, re.IGNORECASE)
        if m_a:
            audio_url = html.unescape(m_a.group(1))
    if not audio_url:
        return None

    return {
        "final_url": final_url,
        "audio_url": audio_url,
        "shownotes": shownotes,
        "metadata": {
            "title": title,
            "part_title": "",
            "page": 1,
            "total_pages": 1,
            "author": author,
            "duration_sec": duration_sec,
            "description": description[:500],
        },
    }


def ytdlp_base_args(
    yt_dlp_bin: str,
    ffmpeg_bin: str | None,
    cookies_from_browser: str | None,
    cookie_file: Path | None = None,
) -> list[str]:
    args = [yt_dlp_bin, "--no-playlist", "--no-warnings"]
    if ffmpeg_bin:
        args.extend(["--ffmpeg-location", ffmpeg_bin])
    if cookies_from_browser:
        args.extend(["--cookies-from-browser", cookies_from_browser])
    elif cookie_file and cookie_file.is_file():
        args.extend(["--cookies", str(cookie_file)])
    return args


def ytdlp_get_info(
    url: str,
    platform: str,
    base_args: list[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    proc = run_cmd([*base_args, "--dump-single-json", "--skip-download", url], timeout=60)
    if proc.returncode != 0:
        err_text = (proc.stderr or proc.stdout or "").strip()
        code, hint = classify_ytdlp_error(err_text)
        fail(code, err_text.splitlines()[-1] if err_text else "yt-dlp 获取视频信息失败。", hint, platform=platform, url=url)
    try:
        info = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        fail("UPSTREAM_BROKEN", f"yt-dlp 元数据无法解析：{exc}", "请尝试 `uv tool upgrade yt-dlp`。", platform=platform, url=url)
    metadata = {
        "title": info.get("title") or "",
        "part_title": info.get("chapter") or "",
        "page": info.get("playlist_index") or 1,
        "total_pages": info.get("n_entries") or 1,
        "author": info.get("uploader") or info.get("channel") or "",
        "duration_sec": int(info.get("duration") or 0),
        "description": (info.get("description") or "")[:500].strip(),
    }
    return info, metadata


def ytdlp_download_media(
    url: str,
    platform: str,
    base_args: list[str],
    work_dir: Path,
    *,
    kind: str,  # "audio" | "video"
    prefer_hd: bool = False,
) -> Path:
    if kind == "video":
        if prefer_hd:
            fmt = "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080][ext=mp4]/b[height<=1080]/best[ext=mp4]/best"
        else:
            fmt = "bv*[height<=480][ext=mp4]+ba[ext=m4a]/b[height<=480][ext=mp4]/worst[ext=mp4]/worst"
        out_tmpl = str(work_dir / "video.%(ext)s")
        dl_args = [*base_args, "-f", fmt, "--merge-output-format", "mp4", "-o", out_tmpl, url]
        glob_pat = "video.*"
    else:
        fmt = "ba[ext=m4a]/ba[ext=mp3]/ba[ext=webm]/ba/b[height<=480][ext=mp4]/worst[ext=mp4]/worst"
        out_tmpl = str(work_dir / "audio.%(ext)s")
        dl_args = [*base_args, "-f", fmt, "-o", out_tmpl, url]
        glob_pat = "audio.*"

    proc = run_cmd(dl_args, timeout=240)
    if proc.returncode != 0:
        err_text = (proc.stderr or proc.stdout or "").strip()
        code, hint = classify_ytdlp_error(err_text)
        fail(code, err_text.splitlines()[-1] if err_text else "yt-dlp 下载媒体失败。", hint, platform=platform, url=url)

    files = sorted(p for p in work_dir.glob(glob_pat) if p.is_file() and not p.name.endswith(".part"))
    if not files:
        fail("UPSTREAM_BROKEN", "yt-dlp 执行完成但未生成媒体文件。", "请检查链接或升级 yt-dlp。", platform=platform, url=url)
    return files[0]


def cmd_doctor() -> None:
    runtime_root = get_runtime_root()
    configure_model_env(runtime_root)

    yt_dlp_bin = find_yt_dlp()
    yt_dlp_info: dict[str, Any] = {"available": False, "path": None, "version": None}
    if yt_dlp_bin:
        yt_dlp_info["available"] = True
        yt_dlp_info["path"] = yt_dlp_bin
        try:
            proc = run_cmd([yt_dlp_bin, "--version"], timeout=15)
            if proc.returncode == 0:
                yt_dlp_info["version"] = proc.stdout.strip().splitlines()[0]
        except Exception:
            pass

    ffmpeg_bin = find_ffmpeg()
    ffprobe_bin = find_ffprobe(ffmpeg_bin)
    ffmpeg_info: dict[str, Any] = {"available": False, "path": None, "version": None, "ffprobe_path": ffprobe_bin}
    if ffmpeg_bin:
        ffmpeg_info["available"] = True
        ffmpeg_info["path"] = ffmpeg_bin
        try:
            proc = run_cmd([ffmpeg_bin, "-version"], timeout=15)
            if proc.returncode == 0 and proc.stdout.strip():
                ffmpeg_info["version"] = proc.stdout.strip().splitlines()[0]
        except Exception:
            pass

    gpu_info: dict[str, Any] = {"torch_available": False, "cuda_available": False, "gpu_name": None, "funasr_available": False}
    try:
        import torch  # type: ignore

        gpu_info["torch_available"] = True
        gpu_info["torch_version"] = torch.__version__
        gpu_info["cuda_available"] = bool(torch.cuda.is_available())
        if torch.cuda.is_available():
            gpu_info["gpu_name"] = torch.cuda.get_device_name(0)
            props = torch.cuda.get_device_properties(0)
            gpu_info["vram_mb"] = round(props.total_memory / (1024 * 1024))
    except Exception as exc:
        gpu_info["torch_error"] = str(exc)

    try:
        import funasr  # type: ignore

        gpu_info["funasr_available"] = True
        gpu_info["funasr_version"] = getattr(funasr, "__version__", "unknown")
    except Exception as exc:
        gpu_info["funasr_error"] = str(exc)

    bili_nav = bili_login.check_nav(runtime_root / "secrets" / "bili_cookies.txt")
    bili_reach: dict[str, Any] = {"reachable": False, "logged_in": bili_nav["logged_in"], "uname": bili_nav["uname"]}
    try:
        data = http_get_json("https://api.bilibili.com/x/web-interface/view?bvid=BV1KSLc6XEEt", headers={"Referer": "https://www.bilibili.com"}, timeout=10)
        bili_reach["reachable"] = data.get("code") == 0
    except Exception as exc:
        bili_reach["error"] = str(exc)

    gemini_sdk = False
    try:
        from google import genai  # type: ignore  # noqa: F401

        gemini_sdk = True
    except Exception:
        pass

    cache_entries = [d for d in (runtime_root / "cache").iterdir() if d.is_dir()]
    print_json(
        {
            "ok": True,
            "python": sys.executable,
            "runtime_root": str(runtime_root),
            "disk_free_gb": {"C": disk_free_gb("C:\\"), "D": disk_free_gb("D:\\")},
            "yt_dlp": yt_dlp_info,
            "ffmpeg": ffmpeg_info,
            "gpu_asr": gpu_info,
            "bilibili": bili_reach,
            "gemini": {"sdk_available": gemini_sdk, "api_key_set": has_gemini_key()},
            "cache": {"dir": str(runtime_root / "cache"), "entries": len(cache_entries), "size_mb": dir_size_mb(runtime_root / "cache")},
        }
    )


def cmd_estimate(args: argparse.Namespace) -> None:
    runtime_root = get_runtime_root()
    raw_url = extract_url_from_text(args.input)
    if not raw_url:
        fail("BAD_INPUT", "未在输入中找到合法的视频/播客 URL。", "请提供 http/https 链接或 B 站 BV 号。")
    url = resolve_redirects(raw_url)
    platform = detect_platform(url)
    warnings: list[str] = []
    duration_sec = 0
    title = ""

    if platform == "bilibili":
        opener, _ = make_bili_opener(runtime_root / "secrets" / "bili_cookies.txt")
        binfo = bili_get_info(url, opener, warnings)
        if binfo:
            duration_sec = binfo["metadata"]["duration_sec"]
            title = binfo["metadata"]["title"]
    elif platform == "xiaoyuzhou":
        xyz = parse_xiaoyuzhou_page(url, warnings)
        if xyz:
            duration_sec = xyz["metadata"]["duration_sec"]
            title = xyz["metadata"]["title"]

    if duration_sec == 0:
        yt_dlp_bin = find_yt_dlp()
        if not yt_dlp_bin:
            fail("NEED_SETUP", "需要 yt-dlp 才能获取该平台时长。", "请确认 yt-dlp 已安装。", platform=platform, url=url)
        base_args = ytdlp_base_args(yt_dlp_bin, find_ffmpeg(), None)
        _, meta = ytdlp_get_info(url, platform, base_args)
        duration_sec = meta["duration_sec"]
        title = meta["title"]

    out_tokens_est = 1500
    presets = []
    for name, fps, res, frames_per_s in [
        ("video_default_1fps_low", 1.0, "low", 70),
        ("video_save_0.5fps_low", 0.5, "low", 35),
        ("audio_only", 0.0, "audio", 0),
        ("video_high_1fps_high", 1.0, "high", 280),
    ]:
        in_tok = duration_sec * (frames_per_s + 25)
        cost_hydrogen = round((in_tok / 1e6) * 1.50 + (out_tokens_est / 1e6) * 7.50, 4)
        cost_flash_lite = round((in_tok / 1e6) * 0.30 + (out_tokens_est / 1e6) * 2.50, 4)
        presets.append(
            {
                "preset": name,
                "fps": fps,
                "resolution": res,
                "est_input_tokens": in_tok,
                "est_output_tokens": out_tokens_est,
                "est_total_tokens": in_tok + out_tokens_est,
                "est_usd_gemini_4_hydrogen": cost_hydrogen,
                "est_usd_gemini_3_5_flash_lite": cost_flash_lite,
            }
        )

    print_json(
        {
            "ok": True,
            "platform": platform,
            "url": url,
            "title": title,
            "duration_sec": duration_sec,
            "duration_mmss": format_mmss(duration_sec),
            "antigravity_5h_quota_for_media": 0,
            "presets": presets,
            "warnings": warnings,
        }
    )


def cmd_fetch(args: argparse.Namespace) -> None:
    runtime_root = get_runtime_root()
    raw_url = extract_url_from_text(args.input)
    if not raw_url:
        fail("BAD_INPUT", "未在输入中找到合法的视频/播客 URL 或 BV 号。", "请提供 B 站/小宇宙/国内视频平台的完整链接。")

    url = resolve_redirects(raw_url)
    platform = detect_platform(url)
    cache_key = compute_cache_key(url, platform)
    cache_dir = runtime_root / "cache" / cache_key
    cache_dir.mkdir(parents=True, exist_ok=True)

    meta_file = cache_dir / "meta.json"
    transcript_file = cache_dir / "transcript.txt"
    frames_dir = cache_dir / "frames"
    frames_manifest = cache_dir / "frames.json"
    gemini_notes = cache_dir / "gemini_notes.md"
    gemini_usage = cache_dir / "gemini_usage.json"

    warnings: list[str] = []
    timings: dict[str, float] = {}
    ffmpeg_bin = find_ffmpeg()
    ffprobe_bin = find_ffprobe(ffmpeg_bin)

    if args.engine == "gemini" and not has_gemini_key():
        fail(
            "NEED_SETUP",
            "未检测到 GEMINI_API_KEY（已检查环境变量与 ~/.env）。",
            "请运行安全 PowerShell 命令添加 GEMINI_API_KEY 到 $HOME\\.env，或去掉 `--engine gemini` 使用免费本地 FunASR + 关键帧。",
            platform=platform,
            url=url,
            exit_code=2,
        )

    want_visual = bool(args.visual or args.refresh_visual)

    # Check cache hit unless --refresh / --refresh-visual
    if not args.refresh and meta_file.is_file():
        cached_meta = json.loads(meta_file.read_text(encoding="utf-8"))
        has_primary = (
            gemini_notes.is_file()
            if args.engine == "gemini"
            else transcript_file.is_file()
        )
        need_visual_now = bool(want_visual and (args.refresh_visual or not frames_manifest.is_file()))
        if has_primary and not need_visual_now:
            frames_data = json.loads(frames_manifest.read_text(encoding="utf-8")) if frames_manifest.is_file() else []
            usage_data = json.loads(gemini_usage.read_text(encoding="utf-8")) if gemini_usage.is_file() else None
            print_json(
                {
                    "ok": True,
                    "cached": True,
                    "platform": platform,
                    "url": url,
                    "cache_key": cache_key,
                    "cache_dir": str(cache_dir),
                    "metadata": cached_meta.get("metadata", {}),
                    "backend_used": cached_meta.get("backend_used"),
                    "timings": cached_meta.get("timings", {}),
                    "transcript_path": str(transcript_file) if transcript_file.is_file() else None,
                    "shownotes_path": cached_meta.get("shownotes_path"),
                    "frames_manifest_path": str(frames_manifest) if frames_manifest.is_file() else None,
                    "frame_count": len(frames_data),
                    "frames": frames_data,
                    "gemini_notes_path": str(gemini_notes) if gemini_notes.is_file() else None,
                    "gemini_usage": usage_data,
                    "warnings": warnings,
                }
            )
            return

    work_dir = runtime_root / "tmp" / f"{WORK_DIR_PREFIX}{uuid.uuid4().hex[:10]}"
    work_dir.mkdir(parents=True, exist_ok=True)
    cookie_file = runtime_root / "secrets" / "bili_cookies.txt"

    try:
        metadata: dict[str, Any] = {}
        backend_used = ""
        shownotes_path: str | None = None
        bili_opener, bili_has_cookie = make_bili_opener(cookie_file)
        if platform == "bilibili" and cookie_file.is_file():
            nav = bili_login.check_nav(cookie_file)
            if not nav.get("logged_in"):
                bili_has_cookie = False
                bili_opener = urllib.request.build_opener()
                warnings.append(
                    "检测到本地 B 站 Cookie 已过期或失效（当前已降级为未登录态，无法获取 AI 字幕与 1080P 高清流），请运行 `login-bili` 重新扫码登录。"
                )
        bili_info = bili_get_info(url, bili_opener, warnings) if platform == "bilibili" else None
        xyz_info = parse_xiaoyuzhou_page(url, warnings) if platform == "xiaoyuzhou" else None

        yt_info: dict[str, Any] | None = None
        yt_base: list[str] | None = None

        def ensure_ytdlp() -> tuple[dict[str, Any], list[str]]:
            nonlocal yt_info, yt_base
            if yt_info is not None and yt_base is not None:
                return yt_info, yt_base
            yt_dlp_bin = find_yt_dlp()
            if not yt_dlp_bin:
                fail("NEED_SETUP", "未检测到 yt-dlp。", "请运行 `uv tool install yt-dlp`。", platform=platform, url=url)
            yt_base = ytdlp_base_args(
                yt_dlp_bin,
                ffmpeg_bin,
                args.cookies_from_browser,
                cookie_file if platform == "bilibili" and bili_has_cookie else None,
            )
            yt_info, yt_meta = ytdlp_get_info(url, platform, yt_base)
            if not metadata:
                metadata.update(yt_meta)
            return yt_info, yt_base

        if bili_info:
            metadata.update(bili_info["metadata"])
        elif xyz_info:
            metadata.update(xyz_info["metadata"])
            if xyz_info["shownotes"]:
                sn = cache_dir / "shownotes.txt"
                sn.write_text(xyz_info["shownotes"], encoding="utf-8")
                shownotes_path = str(sn)

        need_video_file = bool(want_visual or (args.engine == "gemini" and args.gemini_mode == "video"))
        video_local: Path | None = None

        # Check if we only need visual keyframes added to an existing cached transcript
        has_transcript = transcript_file.is_file() and not args.refresh and args.engine != "gemini"
        if not has_transcript and args.engine in ("auto", "local"):
            # Tier 1: Subtitles
            sub_lines: list[str] | None = None
            if bili_info:
                sub_lines = bili_try_subtitle(bili_info, bili_opener, warnings)
                if sub_lines:
                    transcript_file.write_text("\n".join(sub_lines) + "\n", encoding="utf-8")
                    backend_used = "bilibili_api_subtitle_cookie" if bili_has_cookie else "bilibili_api_subtitle"
            elif xyz_info and args.subtitle_only:
                if shownotes_path:
                    shutil.copyfile(shownotes_path, transcript_file)
                    backend_used = "xiaoyuzhou_shownotes"
                else:
                    fail("NOT_FOUND", "小宇宙播客页面没有文字 Shownotes。", "请去掉 `--subtitle-only` 使用本地语音识别。", platform=platform, url=url)
            elif not bili_info and not xyz_info:
                yt_info, yt_base = ensure_ytdlp()
                lang = pick_best_sub_lang(yt_info)
                if lang:
                    sub_proc = run_cmd(
                        [*yt_base, "--write-subs", "--write-auto-subs", "--sub-langs", lang, "--skip-download", "-o", str(work_dir / "sub.%(ext)s"), url],
                        timeout=60,
                    )
                    sub_files = [p for p in work_dir.glob("sub.*") if p.suffix.lower() in {".vtt", ".srt", ".ass", ".lrc", ".json3"}]
                    if sub_proc.returncode == 0 and sub_files:
                        cleaned = clean_subtitle_file(sub_files[0])
                        if cleaned.strip():
                            transcript_file.write_text(cleaned + "\n", encoding="utf-8")
                            backend_used = f"yt_dlp_subtitle({lang})"

            if not transcript_file.is_file() or args.refresh:
                if backend_used == "":
                    if args.subtitle_only:
                        hint = (
                            "可使用 `login-bili` 扫码登录后获取 B 站 AI 字幕，或去掉 `--subtitle-only` 用本地 RTX 4070 FunASR 转录。"
                            if platform == "bilibili"
                            else "请去掉 `--subtitle-only`，使用本地 FunASR 转录。"
                        )
                        fail("NOT_FOUND", "未获取到公开字幕。", hint, platform=platform, url=url)

                    # Tier 2: Audio download + ffmpeg 16k WAV + FunASR GPU
                    if not ffmpeg_bin:
                        fail("NEED_SETUP", "本地转录需要 ffmpeg，但当前未检测到。", "请运行 `winget install -e --id Gyan.FFmpeg`。", platform=platform, url=url)

                    t_dl0 = time.perf_counter()
                    raw_audio = work_dir / "audio_src.m4a"
                    dl_ok = False
                    if bili_info:
                        try:
                            dl_ok = bili_download_audio(bili_info, raw_audio, bili_opener)
                        except Exception as exc:
                            warnings.append(f"B站音频直链异常，改用 yt-dlp：{exc}")
                    elif xyz_info:
                        ext = Path(urllib.parse.urlparse(xyz_info["audio_url"]).path).suffix or ".m4a"
                        raw_audio = work_dir / f"audio_src{ext}"
                        try:
                            download_file(xyz_info["audio_url"], raw_audio, headers={"Referer": xyz_info["final_url"]}, timeout=240)
                            dl_ok = raw_audio.is_file() and raw_audio.stat().st_size > 0
                        except Exception as exc:
                            warnings.append(f"小宇宙音频直链异常，改用 yt-dlp：{exc}")

                    if not dl_ok:
                        _, yt_base = ensure_ytdlp()
                        raw_audio = ytdlp_download_media(url, platform, yt_base, work_dir, kind="audio")
                    timings["audio_download_s"] = round(time.perf_counter() - t_dl0, 2)

                    t_wav0 = time.perf_counter()
                    wav_16k = work_dir / "audio_16k.wav"
                    convert_to_16k_wav(ffmpeg_bin, raw_audio, wav_16k)
                    timings["wav_convert_s"] = round(time.perf_counter() - t_wav0, 2)

                    asr_res = run_funasr_transcribe(wav_16k, transcript_file, runtime_root)
                    timings["model_load_s"] = asr_res.get("model_load_s", 0.0)
                    timings["asr_s"] = asr_res.get("asr_s", 0.0)
                    if not metadata.get("duration_sec") and asr_res.get("duration_s"):
                        metadata["duration_sec"] = int(asr_res["duration_s"])
                    backend_used = f"funasr({asr_res.get('device', 'cpu')})"

        elif args.engine == "gemini":
            if args.gemini_mode == "video":
                t_dl0 = time.perf_counter()
                prefer_hd = args.resolution != "low"
                video_local = work_dir / ("video_hd.mp4" if prefer_hd else "video_low.mp4")
                dl_ok = False
                if bili_info:
                    dl_ok = bili_download_video(bili_info, video_local, bili_opener, ffmpeg_bin, need_audio=True, warnings=warnings, prefer_hd=prefer_hd)
                if not dl_ok:
                    _, yt_base = ensure_ytdlp()
                    video_local = ytdlp_download_media(url, platform, yt_base, work_dir, kind="video", prefer_hd=prefer_hd)
                timings["video_download_s"] = round(time.perf_counter() - t_dl0, 2)
                g_res = run_gemini_analyze(
                    video_local,
                    gemini_notes,
                    gemini_usage,
                    mode="video",
                    model=args.gemini_model,
                    fps=args.fps,
                    resolution=args.resolution,
                    title=metadata.get("title", ""),
                )
            else:
                t_dl0 = time.perf_counter()
                raw_audio = work_dir / "audio_src.m4a"
                dl_ok = False
                if bili_info:
                    dl_ok = bili_download_audio(bili_info, raw_audio, bili_opener)
                elif xyz_info:
                    ext = Path(urllib.parse.urlparse(xyz_info["audio_url"]).path).suffix or ".m4a"
                    raw_audio = work_dir / f"audio_src{ext}"
                    download_file(xyz_info["audio_url"], raw_audio, headers={"Referer": xyz_info["final_url"]}, timeout=240)
                    dl_ok = raw_audio.is_file()
                if not dl_ok:
                    _, yt_base = ensure_ytdlp()
                    raw_audio = ytdlp_download_media(url, platform, yt_base, work_dir, kind="audio")
                timings["audio_download_s"] = round(time.perf_counter() - t_dl0, 2)
                g_res = run_gemini_analyze(
                    raw_audio,
                    gemini_notes,
                    gemini_usage,
                    mode="audio",
                    model=args.gemini_model,
                    fps=args.fps,
                    resolution=args.resolution,
                    title=metadata.get("title", ""),
                )
            timings["gemini_s"] = (g_res.get("usage") or {}).get("elapsed_s", 0.0)
            backend_used = f"gemini({args.gemini_model},{args.gemini_mode})"

        # Visual keyframes if requested
        if need_video_file and want_visual and (args.refresh or args.refresh_visual or not frames_manifest.is_file()):
            if not ffmpeg_bin:
                fail("NEED_SETUP", "提取关键帧需要 ffmpeg。", "请安装 Gyan.FFmpeg 后重试。", platform=platform, url=url)
            if video_local is None or not video_local.is_file():
                t_vdl0 = time.perf_counter()
                video_local = work_dir / "video_hd.mp4"
                dl_ok = False
                if bili_info:
                    dl_ok = bili_download_video(bili_info, video_local, bili_opener, ffmpeg_bin, need_audio=False, warnings=warnings, prefer_hd=True)
                if not dl_ok:
                    _, yt_base = ensure_ytdlp()
                    video_local = ytdlp_download_media(url, platform, yt_base, work_dir, kind="video", prefer_hd=True)
                timings["video_download_s"] = round(time.perf_counter() - t_vdl0, 2)

            t_kf0 = time.perf_counter()
            run_keyframes_extract(video_local, frames_dir, frames_manifest, ffmpeg_bin, ffprobe_bin, args.max_frames, max_gap=args.max_gap)
            timings["keyframes_s"] = round(time.perf_counter() - t_kf0, 2)

        # Merge & save metadata
        existing_meta: dict[str, Any] = {}
        if meta_file.is_file():
            try:
                existing_meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        if not backend_used:
            backend_used = existing_meta.get("backend_used") or ""
        merged_timings = {**existing_meta.get("timings", {}), **timings}
        final_meta = {
            "platform": platform,
            "url": url,
            "cache_key": cache_key,
            "metadata": metadata or existing_meta.get("metadata", {}),
            "backend_used": backend_used,
            "shownotes_path": shownotes_path or existing_meta.get("shownotes_path"),
            "timings": merged_timings,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        meta_file.write_text(json.dumps(final_meta, ensure_ascii=False, indent=2), encoding="utf-8")

        try:
            auto_max_mb = float(os.environ.get("CVS_CACHE_MAX_MB", "1024"))
            auto_max_days = int(os.environ.get("CVS_CACHE_MAX_DAYS", "30"))
            prune_res = prune_cache(
                runtime_root / "cache",
                max_mb=auto_max_mb,
                max_days=auto_max_days,
                exclude_key=cache_key,
            )
            if prune_res["removed"]:
                warnings.append(
                    f"已自动清理过期或超限缓存 {len(prune_res['removed'])} 项（释放 {prune_res['freed_mb']} MB）：{', '.join(prune_res['removed'])}"
                )
        except Exception:
            pass

        frames_data = json.loads(frames_manifest.read_text(encoding="utf-8")) if frames_manifest.is_file() else []
        usage_data = json.loads(gemini_usage.read_text(encoding="utf-8")) if gemini_usage.is_file() else None

        print_json(
            {
                "ok": True,
                "cached": False,
                "platform": platform,
                "url": url,
                "cache_key": cache_key,
                "cache_dir": str(cache_dir),
                "metadata": final_meta["metadata"],
                "backend_used": backend_used,
                "timings": merged_timings,
                "transcript_path": str(transcript_file) if transcript_file.is_file() else None,
                "shownotes_path": final_meta["shownotes_path"],
                "frames_manifest_path": str(frames_manifest) if frames_manifest.is_file() else None,
                "frame_count": len(frames_data),
                "frames": frames_data,
                "gemini_notes_path": str(gemini_notes) if gemini_notes.is_file() else None,
                "gemini_usage": usage_data,
                "warnings": warnings,
            }
        )
    finally:
        if not args.keep_tmp:
            shutil.rmtree(work_dir, ignore_errors=True)


def _entry_last_active_ts(entry_dir: Path) -> float:
    meta_path = entry_dir / "meta.json"
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            updated_at = meta.get("updated_at")
            if isinstance(updated_at, str) and updated_at:
                return datetime.fromisoformat(updated_at.replace("Z", "+00:00")).timestamp()
        except Exception:
            pass
    mtimes = [p.stat().st_mtime for p in entry_dir.rglob("*") if p.is_file()]
    return max(mtimes) if mtimes else entry_dir.stat().st_mtime


def prune_cache(
    cache_root: Path,
    *,
    max_mb: float = 1024.0,
    max_days: int = 30,
    exclude_key: str | None = None,
) -> dict[str, Any]:
    if not cache_root.is_dir():
        return {"removed": [], "freed_mb": 0.0, "remaining_mb": 0.0, "remaining_entries": 0}

    now_ts = time.time()
    records: list[tuple[Path, str, float, float]] = []
    for d in cache_root.iterdir():
        if not d.is_dir():
            continue
        records.append((d, d.name, _entry_last_active_ts(d), dir_size_mb(d)))

    removed: list[str] = []
    freed_mb = 0.0
    kept: list[tuple[Path, str, float, float]] = []

    for d, key, ts, size_mb in records:
        if max_days > 0 and key != exclude_key and (now_ts - ts) > max_days * 86400:
            shutil.rmtree(d, ignore_errors=True)
            removed.append(key)
            freed_mb += size_mb
        else:
            kept.append((d, key, ts, size_mb))

    total_mb = sum(item[3] for item in kept)
    if max_mb > 0 and total_mb > max_mb:
        evict_candidates = sorted(
            [item for item in kept if item[1] != exclude_key],
            key=lambda x: x[2],
        )
        evicted_keys: set[str] = set()
        for d, key, _ts, size_mb in evict_candidates:
            if total_mb <= max_mb:
                break
            shutil.rmtree(d, ignore_errors=True)
            removed.append(key)
            evicted_keys.add(key)
            freed_mb += size_mb
            total_mb -= size_mb
        kept = [item for item in kept if item[1] not in evicted_keys]

    return {
        "removed": removed,
        "freed_mb": round(freed_mb, 2),
        "remaining_mb": round(dir_size_mb(cache_root), 2),
        "remaining_entries": len(kept),
    }


def cmd_cache(args: argparse.Namespace) -> None:
    runtime_root = get_runtime_root()
    cache_root = runtime_root / "cache"
    if args.cache_cmd == "list":
        entries = []
        for d in sorted(cache_root.iterdir()):
            if not d.is_dir():
                continue
            m = {}
            if (d / "meta.json").is_file():
                try:
                    m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
                except Exception:
                    pass
            frames = []
            if (d / "frames.json").is_file():
                try:
                    frames = json.loads((d / "frames.json").read_text(encoding="utf-8"))
                except Exception:
                    pass
            entries.append(
                {
                    "cache_key": d.name,
                    "title": ((m.get("metadata") or {}).get("title") or ""),
                    "page": ((m.get("metadata") or {}).get("page") or 1),
                    "size_mb": dir_size_mb(d),
                    "has_transcript": (d / "transcript.txt").is_file(),
                    "frame_count": len(frames),
                    "has_gemini_notes": (d / "gemini_notes.md").is_file(),
                }
            )
        print_json({"ok": True, "cache_dir": str(cache_root), "total_size_mb": dir_size_mb(cache_root), "entries": entries})
        return

    if args.cache_cmd == "clear":
        if args.key:
            target = (cache_root / args.key).resolve()
            if target.parent == cache_root.resolve() and target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
                print_json({"ok": True, "cleared": [args.key]})
                return
            fail("NOT_FOUND", f"未找到缓存条目: {args.key}", "先用 `cache list` 查看已有缓存 key。")
        cleared = []
        for d in cache_root.iterdir():
            if d.is_dir():
                shutil.rmtree(d, ignore_errors=True)
                cleared.append(d.name)
        print_json({"ok": True, "cleared": cleared})
        return

    if args.cache_cmd == "prune":
        res = prune_cache(cache_root, max_mb=args.max_mb, max_days=args.days)
        print_json({"ok": True, "cache_dir": str(cache_root), **res})


def cmd_cleanup(work_dir_str: str | None) -> None:
    runtime_root = get_runtime_root()
    removed: list[str] = []
    if work_dir_str:
        p = Path(work_dir_str).expanduser().resolve()
        if p.exists() and p.is_dir() and WORK_DIR_PREFIX in p.name:
            shutil.rmtree(p, ignore_errors=True)
            removed.append(str(p))
    else:
        for base in (runtime_root / "tmp", Path(os.environ.get("TEMP", r"C:\Windows\Temp"))):
            if base.is_dir():
                for p in base.glob(f"{WORK_DIR_PREFIX}*"):
                    if p.is_dir():
                        shutil.rmtree(p, ignore_errors=True)
                        removed.append(str(p))
    print_json({"ok": True, "removed": removed})


def main() -> None:
    parser = argparse.ArgumentParser(description="cn-video-summary orchestrator")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Check runtime environment, GPU, ffmpeg, cookies, and Gemini key")

    p_login = sub.add_parser("login-bili", help="Bilibili QR code login")
    p_login.add_argument("--timeout", type=int, default=180)
    p_login.add_argument("--no-open", action="store_true")

    sub.add_parser("logout-bili", help="Delete saved Bilibili cookies")
    sub.add_parser("bili-status", help="Check Bilibili login status")

    p_est = sub.add_parser("estimate", help="Estimate Gemini API tokens & USD cost before uploading")
    p_est.add_argument("input", help="Video/podcast URL or BV id")

    p_fetch = sub.add_parser("fetch", help="Fetch transcript / ASR / keyframes / Gemini analysis")
    p_fetch.add_argument("input", help="Video/podcast URL or BV id")
    p_fetch.add_argument("--engine", choices=["auto", "local", "gemini"], default="auto")
    p_fetch.add_argument("--visual", action="store_true", help="Extract deduplicated scene-change keyframes")
    p_fetch.add_argument("--max-frames", type=int, default=24)
    p_fetch.add_argument("--max-gap", type=float, default=75.0, help="Fill long intervals > max_gap seconds with extra frames (0 disables)")
    p_fetch.add_argument("--subtitle-only", action="store_true")
    p_fetch.add_argument("--refresh", action="store_true")
    p_fetch.add_argument("--refresh-visual", action="store_true", help="Re-extract keyframes only without re-running transcript/ASR")
    p_fetch.add_argument("--keep-tmp", action="store_true")
    p_fetch.add_argument("--gemini-mode", choices=["video", "audio"], default="video")
    p_fetch.add_argument("--gemini-model", default="gemini-4-hydrogen")
    p_fetch.add_argument("--fps", type=float, default=0.5)
    p_fetch.add_argument("--resolution", choices=["low", "medium", "high"], default="low")
    p_fetch.add_argument("--cookies-from-browser", default=None)

    p_cache = sub.add_parser("cache", help="Inspect or clear cached results")
    p_cache_sub = p_cache.add_subparsers(dest="cache_cmd", required=True)
    p_cache_sub.add_parser("list")
    p_clear = p_cache_sub.add_parser("clear")
    p_clear.add_argument("key", nargs="?", default=None)
    p_prune = p_cache_sub.add_parser("prune", help="Evict expired or LRU-oldest cache entries")
    p_prune.add_argument("--max-mb", type=float, default=1024.0)
    p_prune.add_argument("--days", type=int, default=30)

    p_clean = sub.add_parser("cleanup", help="Remove temporary working directories")
    p_clean.add_argument("work_dir", nargs="?", default=None)

    args = parser.parse_args()
    if args.command == "doctor":
        cmd_doctor()
    elif args.command == "login-bili":
        sys.exit(bili_login.cmd_login(args.timeout, args.no_open))
    elif args.command == "logout-bili":
        sys.exit(bili_login.cmd_logout())
    elif args.command == "bili-status":
        sys.exit(bili_login.cmd_status())
    elif args.command == "estimate":
        cmd_estimate(args)
    elif args.command == "fetch":
        cmd_fetch(args)
    elif args.command == "cache":
        cmd_cache(args)
    elif args.command == "cleanup":
        cmd_cleanup(args.work_dir)


if __name__ == "__main__":
    main()
