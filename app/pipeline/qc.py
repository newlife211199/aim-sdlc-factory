"""Step 5: deterministic ffprobe & frame quality checks producing qc.json."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.doctor import find_binary
from app.secrets import scrub_text


def _parse_fps(rate_str: str) -> float:
    if not rate_str:
        return 0.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            den_f = float(den)
            return round(float(num) / den_f, 2) if den_f else 0.0
        except ValueError:
            return 0.0
    try:
        return round(float(rate_str), 2)
    except ValueError:
        return 0.0


def run_qc(
    project_dir: Path,
    script: dict[str, Any],
    voice_meta: dict[str, Any],
    *,
    ffprobe_bin: str | None = None,
) -> dict[str, Any]:
    """Measure real output properties with ffprobe and persist qc.json."""
    ffprobe = ffprobe_bin or find_binary("ffprobe", "FFPROBE_BIN")
    if not ffprobe:
        raise RuntimeError("Thiếu ffprobe để chạy QC kỹ thuật.")

    video_path = project_dir / "video.mp4"
    expected_frames = len(script.get("scenes") or [])
    voice_status = str(voice_meta.get("voice_status") or "unknown")
    errors: list[str] = []
    warnings: list[str] = []

    width = 0
    height = 0
    fps = 0.0
    video_codec = ""
    audio_codec = ""
    duration_s = 0.0

    if not video_path.is_file() or video_path.stat().st_size == 0:
        errors.append("File video.mp4 không tồn tại hoặc rỗng.")
    else:
        try:
            proc = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-print_format",
                    "json",
                    "-show_format",
                    "-show_streams",
                    str(video_path),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                shell=False,
            )
        except subprocess.TimeoutExpired:
            errors.append("ffprobe quá thời gian chờ (30s).")
            proc = None

        if proc is not None and proc.returncode != 0:
            errors.append(f"ffprobe lỗi: {scrub_text((proc.stderr or '').strip())}")
        elif proc is not None:
            try:
                probe = json.loads(proc.stdout)
                duration_s = round(float(probe.get("format", {}).get("duration") or 0.0), 2)
                for stream in probe.get("streams", []):
                    stype = stream.get("codec_type")
                    if stype == "video" and not video_codec:
                        video_codec = str(stream.get("codec_name") or "")
                        width = int(stream.get("width") or 0)
                        height = int(stream.get("height") or 0)
                        fps = _parse_fps(str(stream.get("r_frame_rate") or ""))
                    elif stype == "audio" and not audio_codec:
                        audio_codec = str(stream.get("codec_name") or "")
            except (json.JSONDecodeError, ValueError, TypeError) as exc:
                errors.append(f"ffprobe trả về dữ liệu không hợp lệ: {scrub_text(str(exc))}")
            else:
                if video_codec != "h264":
                    errors.append(f"Codec video phải là h264 (thực tế: {video_codec or 'none'}).")
                if audio_codec != "aac":
                    errors.append(f"Codec audio phải là aac (thực tế: {audio_codec or 'none'}).")
                if (width, height) != (1080, 1920):
                    errors.append(f"Kích thước phải là 1080x1920 (thực tế: {width}x{height}).")
                if fps < 29.0 or fps > 31.0:
                    errors.append(f"FPS phải ~30 (thực tế: {fps}).")
                if duration_s <= 0:
                    errors.append("Thời lượng video phải > 0 giây.")

    frames = sorted(
        f"frames/{p.name}"
        for p in (project_dir / "frames").glob("frame_*.png")
        if p.is_file() and p.stat().st_size > 0
    )
    if len(frames) != expected_frames:
        errors.append(f"Cần {expected_frames} frame PNG xem trước (thực tế: {len(frames)}).")

    if voice_status == "silent_sample":
        warnings.append("Giọng đọc fallback im lặng (edge-tts lỗi hoặc mất mạng).")

    qc = {
        "project_id": project_dir.name,
        "passed": len(errors) == 0,
        "width": width,
        "height": height,
        "fps": fps,
        "video_codec": video_codec,
        "audio_codec": audio_codec,
        "duration_s": duration_s,
        "voice_status": voice_status,
        "frames": frames,
        "warnings": warnings,
        "errors": errors,
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (project_dir / "qc.json").write_text(
        json.dumps(qc, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return qc
