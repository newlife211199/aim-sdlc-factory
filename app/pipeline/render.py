"""Step 4: render 1080x1920 H.264/AAC MP4 and midpoint scene frames via ffmpeg (and optional CairoSVG)."""

from __future__ import annotations

import subprocess
import tempfile
import textwrap
from pathlib import Path
from typing import Any, Callable

from app.doctor import find_binary, find_vietnamese_font
from app.secrets import scrub_text

WIDTH = 1080
HEIGHT = 1920
FPS = 30


def _ff_escape_path(path: Path) -> str:
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "'\\\\\\''")


def _concat_quote_path(path: Path) -> str:
    escaped = str(path).replace("'", "'\\''")
    return f"file '{escaped}'"


def _strict_url_fetcher(url: str, resource_type: str | None = None) -> bytes:
    raise ValueError(f"External/local SVG resource fetches are disabled: {url}")


def _wrap_text(value: str, width: int) -> str:
    lines: list[str] = []
    for paragraph in str(value or "").splitlines() or [""]:
        wrapped = textwrap.wrap(paragraph.strip(), width=width)
        lines.extend(wrapped or [""])
    return "\n".join(lines)


def _run_ffmpeg(args: list[str], timeout_s: int) -> None:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"ffmpeg quá thời gian chờ ({timeout_s}s).") from exc
    if proc.returncode != 0:
        detail = scrub_text(proc.stderr or "")[-400:].strip()
        raise RuntimeError(f"ffmpeg render thất bại: {detail}")


def _render_card_segment(
    *,
    ffmpeg: str,
    font_path: str,
    scene: dict[str, Any],
    audio_path: Path,
    duration_s: float,
    out_mp4: Path,
    tmp_dir: Path,
    timeout_s: int,
) -> None:
    idx = int(scene["index"])
    label_file = tmp_dir / f"label_{idx:02d}.txt"
    title_file = tmp_dir / f"title_{idx:02d}.txt"
    caption_file = tmp_dir / f"caption_{idx:02d}.txt"
    label_file.write_text(str(scene["accent_label"]), encoding="utf-8")
    title_file.write_text(_wrap_text(scene["title"], 22), encoding="utf-8")
    caption_file.write_text(_wrap_text(scene["caption"], 32), encoding="utf-8")

    bg = str(scene["background"]).lstrip("#")
    ink = str(scene["ink"]).lstrip("#")
    accent = str(scene["accent"]).lstrip("#")
    font_esc = _ff_escape_path(Path(font_path))

    filters = [
        f"drawbox=x=0:y=0:w=iw:h=16:color=0x{accent}:t=fill",
        f"drawbox=x=0:y=ih-18:w='iw*min(1,t/{max(duration_s, 0.1):.2f})':h=18:color=0x{accent}:t=fill",
        f"drawtext=fontfile='{font_esc}':textfile='{_ff_escape_path(label_file)}':expansion=none:fontcolor=0x{accent}:fontsize=36:x=84:y=160",
        f"drawtext=fontfile='{font_esc}':textfile='{_ff_escape_path(title_file)}':expansion=none:fontcolor=0x{ink}:fontsize=68:line_spacing=16:x=84:y=560",
        f"drawbox=x=84:y=1080:w=160:h=8:color=0x{accent}:t=fill",
        f"drawtext=fontfile='{font_esc}':textfile='{_ff_escape_path(caption_file)}':expansion=none:fontcolor=0x{ink}:fontsize=44:line_spacing=12:x=84:y=1140",
    ]
    _run_ffmpeg(
        [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x{bg}:s={WIDTH}x{HEIGHT}:r={FPS}:d={duration_s:.2f}",
            "-i",
            str(audio_path),
            "-vf",
            ",".join(filters),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(FPS),
            "-c:a",
            "aac",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-shortest",
            str(out_mp4),
        ],
        timeout_s=timeout_s,
    )


def _render_svg_segment(
    *,
    ffmpeg: str,
    scene: dict[str, Any],
    audio_path: Path,
    duration_s: float,
    out_mp4: Path,
    tmp_dir: Path,
    timeout_s: int,
) -> None:
    try:
        import cairosvg  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Thiếu CairoSVG để render chế độ svg. Cài bằng `pip install -r requirements-optional.txt`."
        ) from exc
    png_path = tmp_dir / f"scene_{int(scene['index']):02d}.png"
    cairosvg.svg2png(
        bytestring=str(scene["svg"]).encode("utf-8"),
        write_to=str(png_path),
        output_width=WIDTH,
        output_height=HEIGHT,
        unsafe=False,
        url_fetcher=_strict_url_fetcher,
    )
    _run_ffmpeg(
        [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-loop",
            "1",
            "-t",
            f"{duration_s:.2f}",
            "-i",
            str(png_path),
            "-i",
            str(audio_path),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(FPS),
            "-c:a",
            "aac",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-shortest",
            str(out_mp4),
        ],
        timeout_s=timeout_s,
    )


def render_video(
    script: dict[str, Any],
    scenes: dict[str, Any],
    voice_meta: dict[str, Any],
    out_dir: Path,
    *,
    font_path: str | None = None,
    ffmpeg_bin: str | None = None,
    timeout_s: int = 180,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Render all scene segments, concatenate to video.mp4, and extract midpoint PNG frames."""
    render_mode = str(scenes.get("render_mode") or "card")
    if render_mode not in ("card", "svg"):
        raise ValueError(f"render_mode không hợp lệ: {render_mode}")
    ffmpeg = ffmpeg_bin or find_binary("ffmpeg", "FFMPEG_BIN")
    if not ffmpeg:
        raise RuntimeError("Thiếu ffmpeg. Cài bằng `brew install ffmpeg` hoặc `apt install ffmpeg`.")
    font: str | None = None
    if render_mode == "card":
        font = font_path or find_vietnamese_font()
        if not font:
            raise RuntimeError("Không tìm thấy font tiếng Việt. Đặt biến môi trường FONT_PATH.")

    out_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for old_frame in frames_dir.glob("frame_*.png"):
        old_frame.unlink()

    scene_items = scenes.get("scenes") or []
    segments = voice_meta.get("segments") or []
    total = len(scene_items)
    if total == 0 or len(segments) != total:
        raise RuntimeError("Số cảnh và số file audio không khớp.")

    frame_relpaths: list[str] = []
    with tempfile.TemporaryDirectory(prefix="vf_render_") as tmp:
        tmp_dir = Path(tmp)
        seg_paths: list[Path] = []
        for idx, (scene, seg) in enumerate(zip(scene_items, segments), start=1):
            audio_path = out_dir / seg["path"]
            duration_s = float(seg["duration_s"])
            seg_mp4 = tmp_dir / f"seg_{idx:02d}.mp4"
            if render_mode == "svg":
                _render_svg_segment(
                    ffmpeg=ffmpeg,
                    scene=scene,
                    audio_path=audio_path,
                    duration_s=duration_s,
                    out_mp4=seg_mp4,
                    tmp_dir=tmp_dir,
                    timeout_s=timeout_s,
                )
            else:
                _render_card_segment(
                    ffmpeg=ffmpeg,
                    font_path=str(font),
                    scene=scene,
                    audio_path=audio_path,
                    duration_s=duration_s,
                    out_mp4=seg_mp4,
                    tmp_dir=tmp_dir,
                    timeout_s=timeout_s,
                )
            seg_paths.append(seg_mp4)

            frame_path = frames_dir / f"frame_{idx:02d}.png"
            mid_t = max(0.1, duration_s / 2.0)
            _run_ffmpeg(
                [
                    ffmpeg,
                    "-v",
                    "error",
                    "-y",
                    "-ss",
                    f"{mid_t:.2f}",
                    "-i",
                    str(seg_mp4),
                    "-frames:v",
                    "1",
                    str(frame_path),
                ],
                timeout_s=60,
            )
            frame_relpaths.append(f"frames/{frame_path.name}")
            if progress_cb:
                progress_cb(idx, total + 1, f"Đã dựng {idx}/{total} cảnh")

        concat_file = tmp_dir / "concat.txt"
        concat_file.write_text(
            "\n".join(_concat_quote_path(p) for p in seg_paths),
            encoding="utf-8",
        )
        video_path = out_dir / "video.mp4"
        _run_ffmpeg(
            [
                ffmpeg,
                "-v",
                "error",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(video_path),
            ],
            timeout_s=timeout_s,
        )
        if progress_cb:
            progress_cb(total + 1, total + 1, "Đã ghép video.mp4")

    return {"video_path": str(video_path), "frames": frame_relpaths}
