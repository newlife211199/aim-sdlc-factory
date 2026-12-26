#!/usr/bin/env python3
"""Deterministic triage for software requests on the AIM SDLC Factory board.

The LLM may explain or draft a spec, but scoring and routing live here so the
same request always produces the same gate decision.
"""

from __future__ import annotations

import argparse
import json
import re
import stat
import sys
from pathlib import Path
from typing import Any

MAX_INPUT_BYTES = 1_048_576  # 1 MiB safety cap against accidental oversized/binary input
VALID_TYPES = {"feature", "bug", "chore"}
HIGH_RISK_KEYWORDS = {
    "auth": 25,
    "authentication": 25,
    "payment": 25,
    "billing": 20,
    "migration": 20,
    "delete": 15,
    "security": 25,
    "permission": 20,
    "production": 15,
    "password": 25,
}


class TriageError(ValueError):
    """Raised when a request does not match the input contract."""


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise TriageError(f"Duplicate JSON key '{key}' is not allowed.")
        obj[key] = value
    return obj


def _read_input_bytes(source: str) -> bytes:
    if source == "-":
        raw_bytes = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
    else:
        path = Path(source)
        st = path.stat()
        if not stat.S_ISREG(st.st_mode):
            raise TriageError(f"Input path must be a regular file: {source}")
        with path.open("rb") as fh:
            raw_bytes = fh.read(MAX_INPUT_BYTES + 1)
    if len(raw_bytes) > MAX_INPUT_BYTES:
        raise TriageError(
            f"Input exceeds maximum allowed size ({MAX_INPUT_BYTES} bytes)."
        )
    return raw_bytes


def _require_string(data: dict[str, Any], field: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise TriageError(f"Field '{field}' must be a non-empty string.")
    return value.strip()


def _optional_string(data: dict[str, Any], field: str) -> str:
    value = data.get(field)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise TriageError(f"Field '{field}' must be a string.")
    return value.strip()


def _string_list(data: dict[str, Any], field: str) -> list[str]:
    value = data.get(field, [])
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise TriageError(f"Field '{field}' must be a list of strings.")
    return [item.strip() for item in value if item.strip()]


def triage_request(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise TriageError("Request must be a JSON object.")

    request_id = _require_string(data, "id")
    title = _require_string(data, "title")
    request_type = _require_string(data, "type").lower()
    if request_type not in VALID_TYPES:
        raise TriageError(
            f"Field 'type' must be one of: {', '.join(sorted(VALID_TYPES))}."
        )

    description = _optional_string(data, "description")
    user_value = _optional_string(data, "user_value")
    acceptance = _string_list(data, "acceptance_criteria")
    constraints = _string_list(data, "constraints")
    areas = _string_list(data, "affected_areas")

    missing: list[str] = []
    completeness = 100
    if len(description) < 40:
        completeness -= 30
        missing.append("Mô tả đủ rõ (tối thiểu khoảng 40 ký tự)")
    if not user_value:
        completeness -= 20
        missing.append("Giá trị cho người dùng / lý do làm")
    if len(acceptance) < 2:
        completeness -= 30
        missing.append("Ít nhất 2 tiêu chí nghiệm thu kiểm chứng được")
    if not constraints:
        completeness -= 10
        missing.append("Ràng buộc (phạm vi, tương thích, deadline, điều cấm)")
    if not areas:
        completeness -= 10
        missing.append("Khu vực code/hệ thống bị ảnh hưởng")
    completeness = max(0, completeness)

    searchable = " ".join(
        [title, description, user_value, *acceptance, *constraints, *areas]
    ).lower()
    risk_reasons: list[str] = []
    risk = {"feature": 20, "bug": 30, "chore": 10}[request_type]
    if len(areas) > 1:
        extra = min(20, (len(areas) - 1) * 10)
        risk += extra
        risk_reasons.append(f"Chạm {len(areas)} khu vực (+{extra})")
    for keyword, points in HIGH_RISK_KEYWORDS.items():
        if re.search(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", searchable):
            risk += points
            risk_reasons.append(f"Từ khóa rủi ro '{keyword}' (+{points})")
    if len(acceptance) < 2:
        risk += 15
        risk_reasons.append("Thiếu tiêu chí nghiệm thu (+15)")
    risk = min(100, risk)

    estimate_points = 1 + len(areas) + max(0, len(acceptance) - 2)
    if risk >= 70:
        estimate_points += 3
    elif risk >= 45:
        estimate_points += 1

    if completeness < 60:
        decision = "needs-info"
        next_station = "intake"
        gate = "human"
        rationale = "Yêu cầu chưa đủ thông tin để viết spec đáng tin cậy."
    elif risk >= 70:
        decision = "spec-review"
        next_station = "spec"
        gate = "human"
        rationale = "Đủ thông tin nhưng rủi ro cao; cần người duyệt spec trước khi build."
    else:
        decision = "ready-for-spec"
        next_station = "spec"
        gate = "auto"
        rationale = "Đủ thông tin và rủi ro trong ngưỡng; chuyển sang viết spec."

    return {
        "id": request_id,
        "title": title,
        "type": request_type,
        "completeness_score": completeness,
        "risk_score": risk,
        "estimate_points": estimate_points,
        "decision": decision,
        "next_station": next_station,
        "gate": gate,
        "missing_information": missing,
        "risk_reasons": risk_reasons,
        "rationale": rationale,
    }


def render_markdown(result: dict[str, Any]) -> str:
    missing = result["missing_information"] or ["Không thiếu thông tin bắt buộc."]
    risks = result["risk_reasons"] or ["Không phát hiện yếu tố rủi ro cộng thêm."]
    return "\n".join(
        [
            f"# Triage {result['id']} — {result['title']}",
            "",
            f"- Loại: `{result['type']}`",
            f"- Độ đầy đủ: **{result['completeness_score']}/100**",
            f"- Rủi ro: **{result['risk_score']}/100**",
            f"- Ước lượng: **{result['estimate_points']} điểm**",
            f"- Quyết định: **{result['decision']}**",
            f"- Trạm tiếp theo: `{result['next_station']}` (cổng: `{result['gate']}`)",
            f"- Lý do: {result['rationale']}",
            "",
            "## Thông tin còn thiếu",
            *[f"- {item}" for item in missing],
            "",
            "## Yếu tố rủi ro",
            *[f"- {item}" for item in risks],
            "",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="Path to a request JSON file, or '-' for stdin")
    parser.add_argument(
        "--format", choices=("json", "markdown"), default="json", help="Output format"
    )
    args = parser.parse_args(argv)

    try:
        raw = _read_input_bytes(args.input).decode("utf-8")
        result = triage_request(json.loads(raw, object_pairs_hook=_reject_duplicate_keys))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TriageError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.format == "markdown":
        print(render_markdown(result), end="")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
