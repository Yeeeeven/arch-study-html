#!/usr/bin/env python3
"""Local FunASR GPU audio transcriber producing [MM:SS] timestamped transcripts."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import wave
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def configure_model_caches() -> Path:
    root = Path(os.environ.get("CVS_HOME", r"D:\cn-video-summary"))
    bin_dir = root / "bin"
    if bin_dir.is_dir():
        os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
    models_dir = root / "models"
    ms_dir = models_dir / "modelscope"
    hf_dir = models_dir / "hf"
    torch_dir = models_dir / "torch"
    for d in (ms_dir, hf_dir, torch_dir):
        d.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MODELSCOPE_CACHE", str(ms_dir))
    os.environ.setdefault("HF_HOME", str(hf_dir))
    os.environ.setdefault("TORCH_HOME", str(torch_dir))
    return models_dir


def format_mmss(seconds: float) -> str:
    total = max(0, int(seconds))
    mins, secs = divmod(total, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def get_wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return frames / float(rate) if rate else 0.0


def build_lines_from_sentences(sentences: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    buf_text: list[str] = []
    buf_start_ms: float | None = None

    for sent in sentences:
        txt = str(sent.get("text") or "").strip()
        if not txt:
            continue
        start_ms = float(sent.get("start") or 0.0)
        if buf_start_ms is None:
            buf_start_ms = start_ms
        buf_text.append(txt)
        joined = "".join(buf_text)
        elapsed_ms = start_ms - buf_start_ms
        if len(joined) >= 45 or elapsed_ms >= 10000 or joined.endswith(("。", "？", "！", ".", "?", "!")):
            if len(joined) >= 18 or elapsed_ms >= 8000:
                lines.append(f"[{format_mmss(buf_start_ms / 1000.0)}] {joined}")
                buf_text = []
                buf_start_ms = None

    if buf_text and buf_start_ms is not None:
        lines.append(f"[{format_mmss(buf_start_ms / 1000.0)}] {''.join(buf_text)}")
    return lines


def build_lines_from_timestamps(text: str, timestamps: list[list[float]], duration_s: float) -> list[str]:
    text = text.strip()
    if not text:
        return []
    parts = [p.strip() for p in re.split(r"(?<=[。？！?!；;])", text) if p.strip()]
    if not parts:
        return [f"[00:00] {text}"]

    # Clean non-whitespace char count aligns roughly with token timestamps
    clean_len = max(len(re.sub(r"[\s，。？！、；：“”‘’（）,.?!;:\-\"'()]", "", text)), 1)
    ts_count = len(timestamps)

    lines: list[str] = []
    char_cursor = 0
    buf = ""
    buf_start_s: float | None = None

    for part in parts:
        ratio = min(char_cursor / clean_len, 0.999)
        if ts_count > 0:
            idx = min(int(ratio * ts_count), ts_count - 1)
            sec = float(timestamps[idx][0]) / 1000.0
        else:
            sec = ratio * duration_s

        if buf_start_s is None:
            buf_start_s = sec
        buf += part
        stripped_part = re.sub(r"[\s，。？！、；：“”‘’（）,.?!;:\-\"'()]", "", part)
        char_cursor += len(stripped_part)

        if len(buf) >= 35 or (sec - buf_start_s) >= 12.0:
            lines.append(f"[{format_mmss(buf_start_s)}] {buf}")
            buf = ""
            buf_start_s = None

    if buf and buf_start_s is not None:
        lines.append(f"[{format_mmss(buf_start_s)}] {buf}")
    return lines


def extract_transcript_lines(result: list[dict[str, Any]], duration_s: float) -> list[str]:
    if not result:
        return []
    item = result[0] or {}
    sentence_info = item.get("sentence_info")
    if isinstance(sentence_info, list) and sentence_info:
        lines = build_lines_from_sentences(sentence_info)
        if lines:
            return lines

    text = str(item.get("text") or "").strip()
    timestamps = item.get("timestamp")
    if text and isinstance(timestamps, list) and timestamps:
        return build_lines_from_timestamps(text, timestamps, duration_s)

    if text:
        # Fallback: split uniformly by sentence length
        parts = [p.strip() for p in re.split(r"(?<=[。？！?!；;])", text) if p.strip()]
        total_chars = max(sum(len(p) for p in parts), 1)
        lines = []
        acc = 0
        for p in parts:
            sec = (acc / total_chars) * duration_s
            lines.append(f"[{format_mmss(sec)}] {p}")
            acc += len(p)
        return lines
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="Transcribe 16kHz WAV audio using local FunASR")
    parser.add_argument("wav_path", help="Path to 16kHz mono WAV file")
    parser.add_argument("--output", "-o", required=True, help="Output transcript.txt path")
    parser.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    args = parser.parse_args()

    models_dir = configure_model_caches()
    wav_path = Path(args.wav_path)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if not wav_path.exists():
        print(json.dumps({"ok": False, "error_code": "MISSING_INPUT", "message": f"WAV not found: {wav_path}"}, ensure_ascii=False))
        return 1

    import contextlib

    with contextlib.redirect_stdout(sys.stderr):
        import torch  # noqa: E402
        from funasr import AutoModel  # type: ignore  # noqa: E402

        if args.device in ("auto", "cuda"):
            device = "cuda:0" if torch.cuda.is_available() else "cpu"
        else:
            device = "cpu"

        duration_s = get_wav_duration(wav_path)

        t0 = time.perf_counter()
        model = AutoModel(
            model="paraformer-zh",
            vad_model="fsmn-vad",
            vad_kwargs={"max_single_segment_time": 30000},
            punc_model="ct-punc",
            device=device,
            disable_update=True,
        )
        t_load = time.perf_counter() - t0

        t1 = time.perf_counter()
        try:
            res = model.generate(input=str(wav_path), batch_size_s=300, sentence_timestamp=True)
        except TypeError:
            res = model.generate(input=str(wav_path), batch_size_s=300)
        t_asr = time.perf_counter() - t1

    lines = extract_transcript_lines(res, duration_s)
    out_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    payload = {
        "ok": True,
        "device": device,
        "gpu_name": torch.cuda.get_device_name(0) if device.startswith("cuda") else None,
        "models_dir": str(models_dir),
        "duration_s": round(duration_s, 2),
        "model_load_s": round(t_load, 2),
        "asr_s": round(t_asr, 2),
        "line_count": len(lines),
        "char_count": sum(len(x) for x in lines),
        "transcript_path": str(out_path),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
