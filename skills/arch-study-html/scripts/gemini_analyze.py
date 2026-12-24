#!/usr/bin/env python3
"""Optional Gemini API multimodal analyzer (uses user's GEMINI_API_KEY via google-genai >= 3.5)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def has_gemini_key() -> bool:
    try:
        from dotenv import load_dotenv  # type: ignore

        env_path = Path.home() / ".env"
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False)
    except Exception:
        pass
    return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))


def build_prompt(title: str, mode: str) -> str:
    header = f"视频标题：{title}\n" if title else ""
    if mode == "video":
        return (
            header
            + "请严格基于这段视频的真实画面与语音内容，生成结构化原始分析笔记（简体中文），要求：\n"
            "1. 按时间线列出核心章节与关键转折点，格式为 `[MM:SS] 主题：核心内容`。\n"
            "2. 重点转录画面中出现的 PPT/板书/代码/API 名称/公式/波形图或状态图细节，并标注对应 `[MM:SS]`。\n"
            "3. 提炼关键概念、工作原理、实验现象与讲解人强调的注意事项/常见误区。\n"
            "4. 只记录视频中确实出现或讲到的内容，禁止脑补未出现的细节。"
        )
    return (
        header
        + "请严格基于这段音频的真实语音内容，生成带 `[MM:SS]` 时间戳的结构化语音整理与重点笔记（简体中文），"
        "保留准确的技术术语、API 名称与逻辑因果，禁止编造未提及的内容。"
    )


def extract_usage(interaction: Any, model: str, elapsed_s: float) -> dict[str, Any]:
    usage_obj = getattr(interaction, "usage", None)
    input_tokens = getattr(usage_obj, "total_input_tokens", None) if usage_obj else None
    output_tokens = getattr(usage_obj, "total_output_tokens", None) if usage_obj else None
    total_tokens = getattr(usage_obj, "total_tokens", None) if usage_obj else None
    return {
        "model": model,
        "total_input_tokens": input_tokens,
        "total_output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "elapsed_s": round(elapsed_s, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze video/audio with Gemini Interactions API")
    parser.add_argument("media_path", help="Path to local .mp4/.m4a/.mp3/.wav file")
    parser.add_argument("--output", "-o", required=True, help="Path for gemini_notes.md")
    parser.add_argument("--usage-output", required=True, help="Path for gemini_usage.json")
    parser.add_argument("--mode", default="video", choices=["video", "audio"])
    parser.add_argument("--model", default="gemini-4-hydrogen")
    parser.add_argument("--fps", type=float, default=0.5)
    parser.add_argument("--resolution", default="low", choices=["low", "medium", "high"])
    parser.add_argument("--title", default="")
    args = parser.parse_args()

    if not has_gemini_key():
        print(
            json.dumps(
                {
                    "ok": False,
                    "error_code": "NEED_SETUP",
                    "message": "未检测到 GEMINI_API_KEY（已检查环境变量与 ~/.env）。",
                    "setup_hint": "使用安全 PowerShell Read-Host 命令将 GEMINI_API_KEY 写入 $HOME\\.env 后再重试，或改用默认免费本地 FunASR 引擎。",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2

    media_path = Path(args.media_path)
    out_path = Path(args.output)
    usage_path = Path(args.usage_output)
    if not media_path.exists():
        print(
            json.dumps(
                {"ok": False, "error_code": "MISSING_INPUT", "message": f"媒体文件不存在: {media_path}"},
                ensure_ascii=False,
            )
        )
        return 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    usage_path.parent.mkdir(parents=True, exist_ok=True)

    from google import genai  # type: ignore

    client = genai.Client()
    uploaded = None
    t0 = time.perf_counter()

    try:
        uploaded = client.files.upload(file=str(media_path))
        deadline = time.time() + 600
        while not uploaded.state or uploaded.state.name == "PROCESSING":
            if time.time() > deadline:
                raise TimeoutError("Timed out waiting for Gemini Files API processing.")
            time.sleep(5)
            uploaded = client.files.get(name=uploaded.name)

        if uploaded.state.name == "FAILED":
            raise RuntimeError("Gemini Files API failed to process uploaded media.")

        if args.mode == "video":
            media_block: dict[str, Any] = {
                "type": "video",
                "uri": uploaded.uri,
                "mime_type": uploaded.mime_type,
                "resolution": args.resolution,
                "processing": {"type": "static", "fps": args.fps},
            }
        else:
            media_block = {
                "type": "audio",
                "uri": uploaded.uri,
                "mime_type": uploaded.mime_type,
            }

        prompt = build_prompt(args.title, args.mode)
        interaction = client.interactions.create(
            model=args.model,
            input=[media_block, {"type": "text", "text": prompt}],
            store=False,
        )
        elapsed_s = time.perf_counter() - t0
        notes_text = getattr(interaction, "output_text", None) or ""
        out_path.write_text(notes_text, encoding="utf-8")

        usage = extract_usage(interaction, args.model, elapsed_s)
        usage_path.write_text(json.dumps(usage, ensure_ascii=False, indent=2), encoding="utf-8")

        print(
            json.dumps(
                {
                    "ok": True,
                    "mode": args.mode,
                    "model": args.model,
                    "notes_path": str(out_path),
                    "usage_path": str(usage_path),
                    "usage": usage,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except Exception as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error_code": "GEMINI_API_ERROR",
                    "message": str(exc),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    finally:
        if uploaded is not None and getattr(uploaded, "name", None):
            try:
                client.files.delete(name=uploaded.name)
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
