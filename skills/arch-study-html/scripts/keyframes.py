#!/usr/bin/env python3
"""Extract scene-change keyframes with ffmpeg and deduplicate via imagehash."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def format_mmss(seconds: float) -> str:
    total = max(0, int(seconds))
    mins, secs = divmod(total, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def format_slug_time(seconds: float) -> str:
    total = max(0, int(seconds))
    mins, secs = divmod(total, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs:02d}h{mins:02d}m{secs:02d}s"
    return f"{mins:02d}m{secs:02d}s"


def get_duration(video_path: Path, ffmpeg_bin: str, ffprobe_bin: str | None) -> float:
    if ffprobe_bin:
        try:
            proc = subprocess.run(
                [
                    ffprobe_bin,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(video_path),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            val = float(proc.stdout.strip() or 0.0)
            if val > 0:
                return val
        except Exception:
            pass
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-i", str(video_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0


def run_ffmpeg_extract(
    ffmpeg_bin: str,
    video_path: Path,
    out_dir: Path,
    vf_expr: str,
) -> list[tuple[Path, float]]:
    for old in out_dir.glob("raw_*.jpg"):
        old.unlink(missing_ok=True)

    pattern = str(out_dir / "raw_%04d.jpg")
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-y",
        "-i",
        str(video_path),
        "-vf",
        vf_expr,
        "-fps_mode",
        "vfr",
        "-q:v",
        "2",
        pattern,
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {proc.stderr[-800:]}")

    pts_list = [float(m.group(1)) for m in re.finditer(r"pts_time:([0-9]+(?:\.[0-9]+)?)", proc.stderr)]
    raw_files = sorted(out_dir.glob("raw_*.jpg"))
    pairs: list[tuple[Path, float]] = []
    for idx, fpath in enumerate(raw_files):
        sec = pts_list[idx] if idx < len(pts_list) else float(idx * 10)
        pairs.append((fpath, sec))
    return pairs


def deduplicate_frames(
    pairs: list[tuple[Path, float]],
    min_gap: float,
    hash_dist: int,
) -> list[tuple[Path, float]]:
    import imagehash  # type: ignore
    from PIL import Image  # type: ignore

    kept: list[tuple[Path, float]] = []
    last_hash = None
    last_sec = -1e9

    for fpath, sec in pairs:
        if (sec - last_sec) < min_gap and kept:
            continue
        with Image.open(fpath) as img:
            cur_hash = imagehash.phash(img)
        if last_hash is not None and abs(cur_hash - last_hash) <= hash_dist:
            continue
        kept.append((fpath, sec))
        last_hash = cur_hash
        last_sec = sec
    return kept


def subsample_uniform(items: list[tuple[Path, float]], max_frames: int) -> list[tuple[Path, float]]:
    if len(items) <= max_frames or max_frames <= 0:
        return items
    if max_frames == 1:
        return [items[0]]
    step = (len(items) - 1) / float(max_frames - 1)
    indices = sorted({round(i * step) for i in range(max_frames)})
    return [items[i] for i in indices]


def extract_single_frame(ffmpeg_bin: str, video_path: Path, sec: float, out_path: Path) -> bool:
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-y",
        "-ss",
        f"{max(0.0, sec):.2f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        "scale='min(1920,iw)':-2",
        "-q:v",
        "2",
        str(out_path),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    return proc.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 0


def fill_long_gaps(
    ffmpeg_bin: str,
    video_path: Path,
    out_dir: Path,
    kept: list[tuple[Path, float]],
    duration_s: float,
    max_gap: float,
    hash_dist: int,
) -> tuple[list[tuple[Path, float]], list[Path], int]:
    for old in out_dir.glob("gap_*.jpg"):
        old.unlink(missing_ok=True)
    if max_gap <= 0 or duration_s <= 0 or not kept:
        return kept, [], 0

    import imagehash  # type: ignore
    from PIL import Image  # type: ignore

    # Stricter threshold than scene-change dedup so same-window coding edits are preserved
    gap_hash_dist = max(2, min(3, hash_dist // 2))
    sorted_kept = sorted(kept, key=lambda x: x[1])
    intervals: list[tuple[float, float, Path | None]] = []
    intervals.append((0.0, sorted_kept[0][1], None))
    for i in range(len(sorted_kept) - 1):
        intervals.append((sorted_kept[i][1], sorted_kept[i + 1][1], sorted_kept[i][0]))
    tail_end = max(0.0, duration_s - 5.0)
    if tail_end > sorted_kept[-1][1]:
        intervals.append((sorted_kept[-1][1], tail_end, sorted_kept[-1][0]))

    created_files: list[Path] = []
    added_items: list[tuple[Path, float]] = []
    seq = 1

    for t0, t1, ref_path in intervals:
        span = t1 - t0
        if span <= max_gap:
            continue
        n_pts = int(span // max_gap)
        prev_hash = None
        if ref_path and ref_path.is_file():
            with Image.open(ref_path) as img:
                prev_hash = imagehash.phash(img)
        for k in range(1, n_pts + 1):
            ts = t0 + k * span / (n_pts + 1)
            out_path = out_dir / f"gap_{seq:04d}.jpg"
            seq += 1
            if not extract_single_frame(ffmpeg_bin, video_path, ts, out_path):
                continue
            created_files.append(out_path)
            with Image.open(out_path) as img:
                cur_hash = imagehash.phash(img)
            if prev_hash is not None and abs(cur_hash - prev_hash) <= gap_hash_dist:
                continue
            added_items.append((out_path, ts))
            prev_hash = cur_hash

    if not added_items:
        return sorted_kept, created_files, 0

    merged = sorted([*sorted_kept, *added_items], key=lambda x: x[1])
    return merged, created_files, len(added_items)


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract and deduplicate keyframes")
    parser.add_argument("video_path")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="")
    parser.add_argument("--threshold", type=float, default=0.28)
    parser.add_argument("--max", dest="max_frames", type=int, default=24)
    parser.add_argument("--min-gap", type=float, default=5.0)
    parser.add_argument("--max-gap", type=float, default=75.0)
    parser.add_argument("--hash-dist", type=int, default=6)
    args = parser.parse_args()

    video_path = Path(args.video_path)
    out_dir = Path(args.output_dir)
    manifest_path = Path(args.manifest)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    # Clear existing final frames if refreshing
    for old in out_dir.glob("frame_*.jpg"):
        old.unlink(missing_ok=True)

    duration_s = get_duration(video_path, args.ffmpeg, args.ffprobe or None)

    vf_scene = f"select='gt(scene,{args.threshold})',scale='min(1920,iw)':-2,showinfo"
    raw_pairs = run_ffmpeg_extract(args.ffmpeg, video_path, out_dir, vf_scene)
    kept = deduplicate_frames(raw_pairs, min_gap=args.min_gap, hash_dist=args.hash_dist)

    # Fallback if too few scene changes (e.g. talking head or static slides)
    if len(kept) < 4:
        interval = max(int(duration_s / max(min(args.max_frames, 12), 4)), 5) if duration_s > 0 else 15
        vf_uniform = f"fps=1/{interval},scale='min(1920,iw)':-2,showinfo"
        raw_pairs = run_ffmpeg_extract(args.ffmpeg, video_path, out_dir, vf_uniform)
        kept = deduplicate_frames(raw_pairs, min_gap=2.0, hash_dist=4)
        if len(kept) < 4 and raw_pairs:
            kept = raw_pairs

    kept, gap_created_files, gap_added = fill_long_gaps(
        args.ffmpeg,
        video_path,
        out_dir,
        kept,
        duration_s,
        args.max_gap,
        args.hash_dist,
    )

    selected = subsample_uniform(kept, args.max_frames)
    selected_paths = {p for p, _ in selected}

    # Delete unused raw/gap frames, rename selected frames cleanly
    for p, _ in raw_pairs:
        if p not in selected_paths:
            p.unlink(missing_ok=True)
    for gp in gap_created_files:
        if gp not in selected_paths:
            gp.unlink(missing_ok=True)

    frames_meta: list[dict[str, Any]] = []
    for idx, (raw_p, sec) in enumerate(selected, start=1):
        final_name = f"frame_{idx:03d}_{format_slug_time(sec)}.jpg"
        final_path = out_dir / final_name
        raw_p.replace(final_path)
        frames_meta.append(
            {
                "index": idx,
                "t": format_mmss(sec),
                "sec": round(sec, 2),
                "path": str(final_path),
            }
        )

    manifest_path.write_text(json.dumps(frames_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": True,
                "duration_s": round(duration_s, 2),
                "raw_candidates": len(raw_pairs),
                "gap_filled_count": gap_added,
                "frame_count": len(frames_meta),
                "frames_dir": str(out_dir),
                "manifest": str(manifest_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
