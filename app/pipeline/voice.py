"""Step 3: per-scene TTS via edge-tts CLI with honest silent fallback."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Callable

from app.doctor import find_binary
from app.secrets import scrub_text

WORDS_PER_SECOND = 2.5


def estimate_duration_s(text: str) -> float:
    words = len(str(text or "").split())
    return max(2.5, round(words / WORDS_PER_SECOND + 0.5, 2))


def probe_duration_s(media_path: Path, ffprobe_bin: str) -> float:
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
                str(media_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("ffprobe quá thời gian chờ (30s).") from exc
    if proc.returncode != 0:
        detail = scrub_text((proc.stderr or "").strip())
        raise RuntimeError(f"ffprobe không đọc được thời lượng: {detail}")
    try:
        return round(float(proc.stdout.strip()), 2)
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        raise RuntimeError(
            f"ffprobe trả về thời lượng không hợp lệ: {scrub_text((proc.stdout or '').strip())}"
        ) from exc


def _create_silent_mp3(out_path: Path, duration_s: float, ffmpeg_bin: str) -> None:
    try:
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=stereo",
                "-t",
                f"{duration_s:.2f}",
                "-c:a",
                "libmp3lame",
                "-q:a",
                "4",
                str(out_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("ffmpeg tạo track im lặng quá thời gian chờ (60s).") from exc
    if proc.returncode != 0 or not out_path.is_file():
        detail = scrub_text((proc.stderr or "").strip())
        raise RuntimeError(f"ffmpeg không tạo được track im lặng: {detail}")


def _run_edge_tts(text: str, voice: str, out_path: Path, edge_tts_bin: str) -> bool:
    try:
        proc = subprocess.run(
            [edge_tts_bin, f"--voice={voice}", f"--text={text}", "--write-media", str(out_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            shell=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 1000


def synthesize_voice(
    script: dict[str, Any],
    out_dir: Path,
    voice: str,
    *,
    ffmpeg_bin: str | None = None,
    ffprobe_bin: str | None = None,
    edge_tts_bin: str | None = None,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Generate per-scene audio tracks and write audio/voice_meta.json."""
    ffmpeg = ffmpeg_bin or find_binary("ffmpeg", "FFMPEG_BIN")
    ffprobe = ffprobe_bin or find_binary("ffprobe", "FFPROBE_BIN")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("Thiếu ffmpeg hoặc ffprobe. Hãy cài đặt trước khi tạo giọng đọc.")
    edge = edge_tts_bin if edge_tts_bin is not None else find_binary("edge-tts", "EDGE_TTS_BIN")

    out_dir.mkdir(parents=True, exist_ok=True)
    scenes = script.get("scenes") or []
    total = len(scenes)
    chosen_silent = str(voice or "").strip().lower() == "silent"
    used_fallback = False
    segments: list[dict[str, Any]] = []

    for idx, scene in enumerate(scenes, start=1):
        audio_path = out_dir / f"scene_{idx:02d}.mp3"
        text = str(scene["text"]).strip()
        seg_status = "silent_chosen"
        if chosen_silent:
            dur_est = estimate_duration_s(text)
            _create_silent_mp3(audio_path, dur_est, ffmpeg)
        elif edge and _run_edge_tts(text, voice, audio_path, edge):
            seg_status = "edge_tts"
        else:
            used_fallback = True
            seg_status = "silent_sample"
            dur_est = estimate_duration_s(text)
            _create_silent_mp3(audio_path, dur_est, ffmpeg)

        duration_s = probe_duration_s(audio_path, ffprobe)
        segments.append(
            {
                "index": idx,
                "path": f"audio/{audio_path.name}",
                "status": seg_status,
                "duration_s": duration_s,
            }
        )
        if progress_cb:
            progress_cb(idx, total, f"{idx}/{total} cảnh ({seg_status})")

    if chosen_silent:
        overall = "silent_chosen"
    elif used_fallback:
        overall = "silent_sample"
    else:
        overall = "edge_tts"

    meta = {"voice": voice, "voice_status": overall, "segments": segments}
    (out_dir / "voice_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return meta
