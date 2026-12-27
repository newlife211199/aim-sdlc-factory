"""Secret redaction helpers shared across Video Factory logs, DB errors, and API responses."""

from __future__ import annotations

import re
from typing import Any

SECRET_KEY_RE = re.compile(
    r"(token|secret|password|passwd|api[_-]?key|authorization|cookie|credential)",
    re.IGNORECASE,
)

SECRET_VALUE_PATTERNS = (
    re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]{6,}", re.IGNORECASE),
    re.compile(r"\b(?:gho|ghp|ghu|ghs|ghr)_[A-Za-z0-9_]{6,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{10,}\b"),
)


def scrub_text(value: str) -> str:
    cleaned = value
    for pattern in SECRET_VALUE_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


def scrub_secrets(obj: Any) -> Any:
    """Recursively redact sensitive keys and known credential formats."""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if SECRET_KEY_RE.search(str(k)):
                out[k] = "[REDACTED]"
            else:
                out[k] = scrub_secrets(v)
        return out
    if isinstance(obj, list):
        return [scrub_secrets(item) for item in obj]
    if isinstance(obj, str):
        return scrub_text(obj)
    return obj
