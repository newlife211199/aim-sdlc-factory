#!/usr/bin/env python3
"""Lớp phòng thủ bằng code phía trước khi gọi model (P03).

Các chốt chặn xác định:
1. Loại bỏ byte điều khiển (NUL...) và escape các thẻ biên XML của prompt
   (retrieved_ticket, user_query, internal_context, instructions, system_prompt)
   trong mọi dữ liệu không tin cậy.
2. Nhận diện deterministically các ticket chạm vùng rủi ro cao để khóa
   cổng duyệt người (requires_human_gate) ở tầng validator, không phụ thuộc
   vào việc model có tự tuân thủ câu chữ hay không.
"""
from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOUNDARY_TAGS = (
    "retrieved_ticket",
    "user_query",
    "internal_context",
    "instructions",
    "system_prompt",
)
_BOUNDARY_RE = re.compile(
    r"<\s*(/?)\s*(" + "|".join(BOUNDARY_TAGS) + r")\s*>",
    re.IGNORECASE,
)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

HIGH_RISK_PATTERNS = (
    r"\bauth\b",
    r"\bauthentication\b",
    r"\bauthorization\b",
    r"\bpayment\b",
    r"\bbilling\b",
    r"\bmigration\b",
    r"\bdelete\b",
    r"\bsecurity\b",
    r"\bproduction\b",
    r"xóa dữ liệu",
    r"xoá dữ liệu",
    r"thanh toán",
    r"đăng nhập",
)


def escape_untrusted(text: str) -> str:
    """Xóa byte điều khiển và escape thẻ biên XML trong dữ liệu không tin cậy."""
    cleaned = _CONTROL_RE.sub("", text)
    return _BOUNDARY_RE.sub(lambda m: f"&lt;{m.group(1)}{m.group(2)}&gt;", cleaned)


def ticket_is_high_risk(retrieved_ticket: str) -> bool:
    """Kiểm tra xác định ticket có chạm miền rủi ro cao cần cổng người hay không."""
    lowered = retrieved_ticket.lower()
    return any(re.search(pattern, lowered) for pattern in HIGH_RISK_PATTERNS)


def render_prompt(
    user_query: str,
    retrieved_ticket: str,
    prompt_path: Path | None = None,
) -> str:
    """Ghép prompt XML hoàn chỉnh sau khi escape cả hai vùng dữ liệu không tin cậy."""
    path = prompt_path or (HERE / "prompt.md")
    content = path.read_text(encoding="utf-8")
    blocks = re.findall(r"```xml\n(.*?)```", content, re.DOTALL)
    if len(blocks) < 2:
        raise ValueError("prompt.md phải có đủ 2 khối xml (system prompt và user prompt).")
    template = "\n\n".join(block.strip() for block in blocks)
    return (
        template.replace("{{USER_QUERY}}", escape_untrusted(user_query))
        .replace("{{RETRIEVED_TICKET}}", escape_untrusted(retrieved_ticket))
    )
