"""Cross-platform self-diagnostics for Mini Video Factory (never exposes secret values)."""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Mapping

FALLBACK_BIN_DIRS = (
    Path.home() / ".local" / "bin",
    Path("/opt/homebrew/bin"),
    Path("/usr/local/bin"),
)

VIETNAMESE_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/noto/NotoSans-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
)


def _safe_is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except OSError:
        return False


def find_binary(
    name: str,
    env_var: str | None = None,
    env: Mapping[str, str] | None = None,
) -> str | None:
    """Resolve an executable path via env override, PATH, and standard local bin dirs."""
    source_env = os.environ if env is None else env
    if env_var:
        override = str(source_env.get(env_var) or "").strip()
        if override and _safe_is_file(Path(override)) and os.access(override, os.X_OK):
            return override
    which_path = source_env.get("PATH") if env is None else source_env.get("PATH", "")
    found = shutil.which(name, path=which_path)
    if found:
        return found
    for directory in FALLBACK_BIN_DIRS:
        candidate = directory / name
        if _safe_is_file(candidate) and os.access(str(candidate), os.X_OK):
            return str(candidate)
    return None


def find_vietnamese_font(env: Mapping[str, str] | None = None) -> str | None:
    """Locate a TTF/TTC font supporting Vietnamese diacritics on macOS or Linux."""
    source_env = os.environ if env is None else env
    override = str(source_env.get("FONT_PATH") or "").strip()
    if override and _safe_is_file(Path(override)):
        return override
    for candidate in VIETNAMESE_FONT_CANDIDATES:
        if _safe_is_file(Path(candidate)):
            return candidate
    return None


def is_cairosvg_available() -> bool:
    return importlib.util.find_spec("cairosvg") is not None


def run_doctor(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Return environment readiness status without leaking any credential values."""
    source_env = os.environ if env is None else env
    ffmpeg_path = find_binary("ffmpeg", "FFMPEG_BIN", source_env)
    ffprobe_path = find_binary("ffprobe", "FFPROBE_BIN", source_env)
    edge_tts_path = find_binary("edge-tts", "EDGE_TTS_BIN", source_env)
    font_path = find_vietnamese_font(source_env)
    cairo_ok = is_cairosvg_available()

    claude_path = find_binary("claude", "CLAUDE_BIN", source_env)
    agy_path = find_binary("agy", "AGY_BIN", source_env)
    gemini_ready = bool(str(source_env.get("GEMINI_API_KEY") or "").strip())
    openai_base = str(source_env.get("AI_API_BASE_URL") or "").strip()
    openai_model = str(source_env.get("AI_MODEL") or "").strip()
    openai_ready = bool(openai_base and openai_model)

    providers = {
        "claude": {"available": bool(claude_path), "detail": "CLI cục bộ" if claude_path else "Chưa cài claude CLI"},
        "agy": {"available": bool(agy_path), "detail": "CLI cục bộ" if agy_path else "Chưa cài agy CLI"},
        "gemini": {"available": gemini_ready, "detail": "Đã cấu hình GEMINI_API_KEY" if gemini_ready else "Thiếu GEMINI_API_KEY"},
        "openai-compat": {
            "available": openai_ready,
            "detail": f"Đã cấu hình ({openai_model})" if openai_ready else "Thiếu AI_API_BASE_URL hoặc AI_MODEL",
        },
    }

    tools = {
        "ffmpeg": {"available": bool(ffmpeg_path), "path": ffmpeg_path},
        "ffprobe": {"available": bool(ffprobe_path), "path": ffprobe_path},
        "edge_tts": {"available": bool(edge_tts_path), "path": edge_tts_path},
        "font": {"available": bool(font_path), "path": font_path},
        "cairosvg": {"available": cairo_ok, "path": "python-module" if cairo_ok else None},
    }

    ready_core = bool(ffmpeg_path and ffprobe_path and font_path)
    any_ai = any(info["available"] for info in providers.values())
    return {
        "ok": ready_core and any_ai,
        "ready_core": ready_core,
        "any_ai_provider": any_ai,
        "python": sys.version.split()[0],
        "tools": tools,
        "ai_providers": providers,
    }
