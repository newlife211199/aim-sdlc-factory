"""Step 0: decompose one user prompt into 1..5 validated video sub-project briefs."""

from __future__ import annotations

from typing import Any

from app.ai_provider import AIProvider, generate_validated_json

MAX_VIDEOS_PER_BATCH = 5
RENDER_MODES = ("card", "svg")
PALETTE_NAMES = ("cream", "chalkboard", "studio")

DECOMPOSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["videos"],
    "additionalProperties": False,
    "properties": {
        "videos": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_VIDEOS_PER_BATCH,
            "items": {
                "type": "object",
                "required": ["title", "topic", "audience", "goal"],
                "additionalProperties": False,
                "properties": {
                    "title": {"type": "string"},
                    "topic": {"type": "string"},
                    "audience": {"type": "string"},
                    "goal": {"type": "string"},
                },
            },
        }
    },
}

_SYSTEM_PROMPT = (
    "Bạn là biên tập viên sản xuất video ngắn tiếng Việt (9:16, dưới 60 giây). "
    "Hãy tách yêu cầu của người dùng thành danh sách từ 1 đến max_videos video ngắn độc lập, "
    "mỗi video có title, topic, audience, goal rõ ràng và không trùng lặp."
)


def validate_briefs(data: dict[str, Any], max_videos: int) -> list[str]:
    if not isinstance(data, dict):
        return ["Dữ liệu phân tách phải là JSON object."]
    errors: list[str] = []
    videos = data.get("videos")
    if not isinstance(videos, list) or not videos:
        return ["Trường 'videos' phải là mảng không rỗng."]
    if len(videos) > max_videos:
        errors.append(f"Số video ({len(videos)}) vượt quá giới hạn max_videos={max_videos}.")
    for idx, item in enumerate(videos, start=1):
        if not isinstance(item, dict):
            errors.append(f"Video #{idx} phải là object.")
            continue
        for field in ("title", "topic", "audience", "goal"):
            if not str(item.get(field) or "").strip():
                errors.append(f"Video #{idx} thiếu trường bắt buộc '{field}'.")
    return errors


def decompose_request(
    prompt: str,
    defaults: dict[str, Any],
    provider: AIProvider,
    *,
    max_videos: int = 3,
) -> list[dict[str, Any]]:
    clean_prompt = str(prompt or "").strip()
    if not clean_prompt:
        raise ValueError("Yêu cầu tạo video không được để trống.")
    if max_videos < 1 or max_videos > MAX_VIDEOS_PER_BATCH:
        raise ValueError(f"max_videos phải nằm trong khoảng 1..{MAX_VIDEOS_PER_BATCH}.")
    render_mode = str(defaults.get("render_mode") or "card")
    palette = str(defaults.get("palette") or "cream")
    if render_mode not in RENDER_MODES:
        raise ValueError(f"render_mode phải là một trong: {', '.join(RENDER_MODES)}.")
    if palette not in PALETTE_NAMES:
        raise ValueError(f"palette phải là một trong: {', '.join(PALETTE_NAMES)}.")

    user_msg = f"Số video tối đa (max_videos): {max_videos}\nYêu cầu người dùng:\n{clean_prompt}"
    parsed, _ = generate_validated_json(
        provider,
        _SYSTEM_PROMPT,
        user_msg,
        DECOMPOSE_SCHEMA,
        lambda payload: validate_briefs(payload, max_videos),
        max_retries=2,
    )
    out: list[dict[str, Any]] = []
    for item in parsed["videos"]:
        out.append(
            {
                "title": str(item["title"]).strip(),
                "topic": str(item["topic"]).strip(),
                "audience": str(item["audience"]).strip(),
                "goal": str(item["goal"]).strip(),
                "render_mode": render_mode,
                "palette": palette,
                "voice": str(defaults.get("voice") or "vi-VN-NamMinhNeural").strip(),
                "ai_provider": str(defaults.get("ai_provider") or "auto").strip(),
            }
        )
    return out
