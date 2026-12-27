"""Step 1: generate and strictly validate a 5-6 scene short-video script."""

from __future__ import annotations

from typing import Any

from app.ai_provider import AIProvider, generate_validated_json

MIN_SCENES = 5
MAX_SCENES = 6
MIN_WORDS = 90
MAX_WORDS = 190

SCRIPT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["hook", "scenes"],
    "additionalProperties": False,
    "properties": {
        "hook": {"type": "string"},
        "scenes": {
            "type": "array",
            "minItems": MIN_SCENES,
            "maxItems": MAX_SCENES,
            "items": {
                "type": "object",
                "required": ["index", "title", "text", "caption"],
                "additionalProperties": False,
                "properties": {
                    "index": {"type": "integer"},
                    "title": {"type": "string"},
                    "text": {"type": "string"},
                    "caption": {"type": "string"},
                },
            },
        },
    },
}

_SYSTEM_PROMPT = (
    "Bạn là biên kịch video ngắn tiếng Việt (9:16, 45-60 giây). "
    "Hãy viết kịch bản gồm đúng 5 hoặc 6 cảnh, tổng lời đọc (text) mục tiêu 130-150 từ "
    "(bắt buộc trong khoảng 90-190 từ). Mỗi cảnh gồm title ngắn in hoa, text tự nhiên dễ đọc thành tiếng, "
    "và caption ngắn dưới 12 từ."
)


def count_words(scenes: list[dict[str, Any]]) -> int:
    return sum(len(str(scene.get("text") or "").split()) for scene in scenes)


def validate_script(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Kịch bản phải là JSON object."]
    if not str(data.get("hook") or "").strip():
        errors.append("Thiếu 'hook' mở đầu.")
    scenes = data.get("scenes")
    if not isinstance(scenes, list):
        return errors + ["Trường 'scenes' phải là mảng."]
    if len(scenes) < MIN_SCENES or len(scenes) > MAX_SCENES:
        errors.append(f"Số cảnh phải nằm trong {MIN_SCENES}..{MAX_SCENES} (hiện có {len(scenes)}).")
    for idx, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            errors.append(f"Cảnh #{idx} phải là object.")
            continue
        for field in ("title", "text", "caption"):
            if not str(scene.get(field) or "").strip():
                errors.append(f"Cảnh #{idx} thiếu '{field}'.")
    words = count_words([s for s in scenes if isinstance(s, dict)])
    if words < MIN_WORDS or words > MAX_WORDS:
        errors.append(f"Tổng số từ ({words}) phải nằm trong khoảng {MIN_WORDS}..{MAX_WORDS}.")
    return errors


def normalize_script(data: dict[str, Any]) -> dict[str, Any]:
    scenes: list[dict[str, Any]] = []
    for idx, scene in enumerate(data["scenes"], start=1):
        scenes.append(
            {
                "index": idx,
                "title": str(scene["title"]).strip(),
                "text": str(scene["text"]).strip(),
                "caption": str(scene["caption"]).strip(),
            }
        )
    return {
        "hook": str(data["hook"]).strip(),
        "scenes": scenes,
        "word_count": count_words(scenes),
    }


def generate_script(brief: dict[str, Any], provider: AIProvider) -> dict[str, Any]:
    prompt = (
        f"Tiêu đề: {brief.get('title', '')}\n"
        f"Chủ đề: {brief.get('topic', '')}\n"
        f"Đối tượng: {brief.get('audience', '')}\n"
        f"Mục tiêu: {brief.get('goal', '')}\n"
    )
    parsed, _ = generate_validated_json(
        provider,
        _SYSTEM_PROMPT,
        prompt,
        SCRIPT_SCHEMA,
        validate_script,
        max_retries=2,
    )
    return normalize_script(parsed)
