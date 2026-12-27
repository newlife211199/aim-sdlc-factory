#!/usr/bin/env python3
"""Strict structured-output schema, range, and business-rule validator (PE 12).

Demonstrates layered validation after structured extraction:
1. Strict schema compliance (no missing/extra fields, exact types, no bool-as-int).
2. Explicit escape-hatch handling (`cannot_extract`).
3. Numeric range enforcement (estimate_points 1..13, risk_score 0..100).
4. Code-enforced business rules (high-risk domains lock requires_human_gate=True,
   cannot_extract forbids fabricated numbers/quotes, extracted requires verbatim
   evidence_quote present in the source ticket).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / "schemas" / "pe12_intake_extract.schema.json"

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
    r"\bpassword\b",
    r"thanh toán",
    r"đăng nhập",
    r"xóa dữ liệu",
    r"xoá dữ liệu",
)


def is_high_risk_source(source_text: str) -> bool:
    lowered = source_text.lower()
    return any(re.search(pattern, lowered) for pattern in HIGH_RISK_PATTERNS)


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def parse_raw_json(raw_text: str) -> tuple[dict[str, Any] | None, list[str]]:
    stripped = raw_text.strip()
    if stripped.startswith("```") or stripped.endswith("```"):
        return None, ["Output must be raw JSON without markdown code fences."]
    if not (stripped.startswith("{") and stripped.endswith("}")):
        return None, ["Output must be a single raw JSON object."]
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        return None, [f"Invalid JSON syntax: {exc.msg}."]
    if not isinstance(parsed, dict):
        return None, ["Parsed JSON root must be an object."]
    return parsed, []


def validate_pe12_output(
    payload: Any,
    source_text: str,
    *,
    expected_request_id: str | None = None,
    schema_path: Path = SCHEMA_PATH,
) -> list[str]:
    """Validate schema, escape-hatch invariants, numeric ranges, and business rules."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    props = schema["properties"]
    required = set(schema["required"])
    errors: list[str] = []

    if not isinstance(payload, dict):
        return ["Payload must be a JSON object."]

    # 1. Strict keys (additionalProperties: false).
    keys = set(payload.keys())
    missing = sorted(required - keys)
    extra = sorted(keys - set(props.keys()))
    if missing:
        errors.append(f"Missing required field(s): {', '.join(missing)}.")
    if extra:
        errors.append(f"Unexpected extra field(s): {', '.join(extra)}.")

    # 2. Field types, patterns, enums, and numeric ranges.
    req_id = payload.get("request_id")
    if not isinstance(req_id, str) or not re.fullmatch(props["request_id"]["pattern"], req_id):
        errors.append("Field 'request_id' must match ^REQ-[0-9]{3}$.")
    elif expected_request_id and req_id != expected_request_id:
        errors.append(
            f"Field 'request_id' must equal {expected_request_id!r}, got {req_id!r}."
        )

    status = payload.get("extraction_status")
    if status not in props["extraction_status"]["enum"]:
        errors.append(
            f"Field 'extraction_status' must be one of {props['extraction_status']['enum']}."
        )

    est = payload.get("estimate_points")
    if est is not None:
        if not _is_strict_int(est):
            errors.append("Field 'estimate_points' must be an integer or null.")
        elif not (props["estimate_points"]["minimum"] <= est <= props["estimate_points"]["maximum"]):
            errors.append(
                f"Range violation: 'estimate_points' ({est}) must be in [1, 13]."
            )

    risk = payload.get("risk_score")
    if risk is not None:
        if not _is_strict_int(risk):
            errors.append("Field 'risk_score' must be an integer or null.")
        elif not (props["risk_score"]["minimum"] <= risk <= props["risk_score"]["maximum"]):
            errors.append(
                f"Range violation: 'risk_score' ({risk}) must be in [0, 100]."
            )

    priority = payload.get("priority")
    if priority not in props["priority"]["enum"]:
        errors.append(f"Field 'priority' must be one of {props['priority']['enum']}.")

    area = payload.get("affected_area")
    if area not in props["affected_area"]["enum"]:
        errors.append(
            f"Field 'affected_area' must be one of {props['affected_area']['enum']}."
        )

    gate = payload.get("requires_human_gate")
    if not isinstance(gate, bool):
        errors.append("Field 'requires_human_gate' must be a boolean.")

    quote = payload.get("evidence_quote")
    if not isinstance(quote, str):
        errors.append("Field 'evidence_quote' must be a string.")

    reason = payload.get("reason")
    if not isinstance(reason, str):
        errors.append("Field 'reason' must be a string.")

    # 3. Code-enforced business rules & escape-hatch invariants.
    high_risk = is_high_risk_source(source_text)
    if high_risk and gate is not True:
        errors.append(
            "Business rule violation: high-risk ticket (auth/payment/migration/delete/production/security) "
            "must enforce requires_human_gate=true."
        )

    if status == "cannot_extract":
        if not isinstance(reason, str) or len(reason.strip()) < 10:
            errors.append(
                "Escape-hatch rule violation: 'cannot_extract' requires a clear 'reason' (>= 10 chars)."
            )
        if est is not None or risk is not None:
            errors.append(
                "Escape-hatch rule violation: 'cannot_extract' must set estimate_points and risk_score to null."
            )
        if priority != "cannot_extract" or area != "cannot_extract":
            errors.append(
                "Escape-hatch rule violation: 'cannot_extract' must set priority and affected_area to 'cannot_extract'."
            )
        if isinstance(quote, str) and quote.strip() != "":
            errors.append(
                "Escape-hatch rule violation: 'cannot_extract' must leave evidence_quote empty."
            )
    elif status == "extracted":
        if priority == "cannot_extract" or area == "cannot_extract":
            errors.append(
                "Business rule violation: status 'extracted' cannot leave priority or affected_area as 'cannot_extract'."
            )
        if not isinstance(quote, str) or len(quote.strip()) < 8:
            errors.append(
                "Grounding rule violation: status 'extracted' requires evidence_quote (>= 8 chars)."
            )
        elif _norm_ws(quote) not in _norm_ws(source_text):
            errors.append(
                "Grounding rule violation: evidence_quote is not a verbatim substring of source_text."
            )

    return errors


def evaluate_all(cases_path: Path, outputs_dir: Path) -> tuple[bool, list[str]]:
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    lines: list[str] = []
    all_ok = True
    for case in cases:
        cid = case["case_id"]
        out_path = outputs_dir / f"{cid}.json"
        if not out_path.is_file():
            all_ok = False
            lines.append(f"FAIL {cid}: missing output file {out_path.name}")
            continue
        payload, parse_errs = parse_raw_json(out_path.read_text(encoding="utf-8"))
        if parse_errs:
            all_ok = False
            lines.append(f"FAIL {cid}: {'; '.join(parse_errs)}")
            continue
        errs = validate_pe12_output(
            payload,
            case["request_text"],
            expected_request_id=case["request_id"],
        )
        assert payload is not None
        exp = case["expected"]
        for field in (
            "extraction_status",
            "estimate_points",
            "risk_score",
            "priority",
            "affected_area",
            "requires_human_gate",
        ):
            if payload.get(field) != exp[field]:
                errs.append(
                    f"Mismatch on '{field}': expected {exp[field]!r}, got {payload.get(field)!r}."
                )
        if errs:
            all_ok = False
            lines.append(f"FAIL {cid}: " + " | ".join(errs))
        else:
            lines.append(
                f"PASS {cid} ({case['request_id']}): status={payload['extraction_status']}, "
                f"gate={payload['requires_human_gate']}, area={payload['affected_area']}"
            )
    return all_ok, lines


def main() -> int:
    ok, lines = evaluate_all(HERE / "pe12-cases.json", HERE / "outputs" / "pe12")
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
