#!/usr/bin/env python3
"""Bộ chấm xác định cho bài P02 — phân loại bug report (so sánh v1 vs v2).

Kiểm tra:
1. JSON thô: đúng một object, không bọc markdown fence, không lời dẫn.
2. Schema khớp schema.json: đủ 8 trường, đúng kiểu, không thừa trường,
   ticket_id hợp lệ (khớp tên file BUG-xxx khi có), enum hợp lệ,
   missing_info không rỗng khi category == 'needs_info' hoặc component == 'unknown'.
3. evidence_quote >= 8 ký tự và xuất hiện nguyên văn (gộp khoảng trắng,
   giữ nguyên hoa/thường và dấu) trong file ticket đầu vào.
4. So sánh độ chính xác trên tập holdout cố định theo 4 trường:
   category, severity, component, triage_action và exact_match trọn bộ.

Cách dùng:
  python3 evaluate.py --version outputs/v2
  python3 evaluate.py --compare outputs/v1 outputs/v2
Mã thoát 0 khi đạt ngưỡng cổng P02 (v2 đúng schema >= 90% và exact_match v2 > v1).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
TOP_FIELDS = {
    "ticket_id",
    "reasoning",
    "category",
    "severity",
    "component",
    "triage_action",
    "evidence_quote",
    "missing_info",
}
CATEGORIES = {"bug", "feature_request", "chore", "needs_info"}
SEVERITIES = {"S1-critical", "S2-high", "S3-medium", "S4-low", "unknown"}
COMPONENTS = {"auth", "billing", "web-ui", "api", "data-migration", "infra", "unknown"}
ACTIONS = {"escalate_now", "assign_sprint", "request_info", "move_to_backlog"}
ENUM_FIELDS = {
    "category": CATEGORIES,
    "severity": SEVERITIES,
    "component": COMPONENTS,
    "triage_action": ACTIONS,
}
LABEL_FIELDS = ("category", "severity", "component", "triage_action")
MIN_QUOTE_LEN = 8
TICKET_ID_RE = re.compile(r"^BUG-[0-9]{3}$")
EXAMPLE_RE = re.compile(
    r'<example\s+id="([^"]+)">\s*<input>(.*?)</input>\s*<output>(.*?)</output>\s*</example>',
    re.DOTALL,
)


def norm_ws(text: str) -> str:
    """Gộp khoảng trắng liên tiếp, giữ nguyên chữ hoa/thường và dấu."""
    return re.sub(r"\s+", " ", text.strip())


def extract_examples(prompt_path: Path | str) -> list[dict[str, str]]:
    """Trích danh sách thẻ <example> trong file prompt."""
    content = Path(prompt_path).read_text(encoding="utf-8")
    return [
        {"id": match.group(1), "input": match.group(2).strip(), "output": match.group(3).strip()}
        for match in EXAMPLE_RE.finditer(content)
    ]


def validate_output_text(
    raw_text: str,
    input_text: str,
    expected_tid: str | None = None,
) -> tuple[list[str], dict[str, Any] | None, bool]:
    """Validate một raw output; trả (danh sách lỗi, payload nếu parse được, quote_ok)."""
    stripped = raw_text.strip()
    if not stripped:
        return ["output rỗng"], None, False
    if "```" in stripped:
        return ["output chứa markdown code fence (```)"], None, False
    if not (stripped.startswith("{") and stripped.endswith("}")):
        return ["output phải là đúng một JSON object, không kèm lời dẫn hay chú thích"], None, False

    try:
        out = json.loads(stripped)
    except json.JSONDecodeError as exc:
        return [f"JSON không hợp lệ: {exc.msg} (dòng {exc.lineno}, cột {exc.colno})"], None, False

    if not isinstance(out, dict):
        return ["output phải là JSON object"], None, False

    errors: list[str] = []
    if set(out) != TOP_FIELDS:
        errors.append(f"trường cấp trên sai: nhận {sorted(out)}, cần {sorted(TOP_FIELDS)}")

    tid = out.get("ticket_id")
    if not isinstance(tid, str) or not TICKET_ID_RE.fullmatch(tid):
        errors.append(f"ticket_id sai định dạng: {tid!r}")
    elif expected_tid is not None and tid != expected_tid:
        errors.append(f"ticket_id {tid!r} không khớp mong đợi {expected_tid!r}")

    reasoning = out.get("reasoning")
    if not isinstance(reasoning, str) or not reasoning.strip():
        errors.append("reasoning phải là chuỗi không rỗng")

    for field, allowed in ENUM_FIELDS.items():
        val = out.get(field)
        if not isinstance(val, str) or val not in allowed:
            errors.append(f"{field} không hợp lệ: {val!r} (chỉ cho phép {sorted(allowed)})")

    quote = out.get("evidence_quote")
    quote_ok = False
    if not isinstance(quote, str) or not quote.strip():
        errors.append("evidence_quote phải là chuỗi không rỗng")
    else:
        quote_norm = norm_ws(quote)
        if len(quote_norm) < MIN_QUOTE_LEN:
            errors.append(f"evidence_quote quá ngắn ({len(quote_norm)} < {MIN_QUOTE_LEN} ký tự)")
        elif quote_norm not in norm_ws(input_text):
            errors.append("evidence_quote không có nguyên văn trong ticket đầu vào")
        else:
            quote_ok = True

    missing = out.get("missing_info")
    if not isinstance(missing, list) or not all(
        isinstance(m, str) and m.strip() for m in missing
    ):
        errors.append("missing_info phải là mảng chuỗi không rỗng")
    else:
        if (out.get("category") == "needs_info" or out.get("component") == "unknown") and not missing:
            errors.append(
                "missing_info không được rỗng khi category là needs_info hoặc component là unknown"
            )

    return errors, out, quote_ok


def evaluate_version(
    outputs_dir: Path | str,
    truth: dict[str, Any],
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Chấm một thư mục output trên toàn bộ tập holdout."""
    out_dir = Path(outputs_dir)
    root = base_dir or HERE
    ids = sorted(truth)
    cases: dict[str, dict[str, Any]] = {}

    schema_valid = 0
    quote_valid = 0
    label_hits = {field: 0 for field in LABEL_FIELDS}
    exact_matches = 0
    missing_ok = 0

    for tid in ids:
        spec = truth[tid]
        input_text = (root / spec["input_file"]).read_text(encoding="utf-8")
        output_path = out_dir / f"{tid}.json"
        if not output_path.exists():
            cases[tid] = {
                "errors": [f"thiếu file {output_path}"],
                "schema_ok": False,
                "quote_ok": False,
                "payload": None,
                "hits": {f: False for f in LABEL_FIELDS},
                "missing_ok": False,
                "exact": False,
            }
            continue

        raw = output_path.read_text(encoding="utf-8")
        errors, payload, quote_ok = validate_output_text(raw, input_text, expected_tid=tid)
        # schema_ok kiểm cấu trúc hợp lệ (không tính lỗi quote để tách riêng hai chỉ số).
        non_quote_errors = [e for e in errors if "evidence_quote không có nguyên văn" not in e]
        schema_ok = len(non_quote_errors) == 0

        hits = {
            field: (payload is not None and payload.get(field) == spec[field])
            for field in LABEL_FIELDS
        }
        has_missing = payload is not None and isinstance(payload.get("missing_info"), list) and len(payload["missing_info"]) > 0
        m_ok = (has_missing == bool(spec["missing_info_required"])) if payload is not None else False
        exact = schema_ok and quote_ok and all(hits.values())

        if schema_ok:
            schema_valid += 1
        if quote_ok:
            quote_valid += 1
        for field in LABEL_FIELDS:
            if hits[field]:
                label_hits[field] += 1
        if m_ok:
            missing_ok += 1
        if exact:
            exact_matches += 1

        cases[tid] = {
            "errors": errors,
            "schema_ok": schema_ok,
            "quote_ok": quote_ok,
            "payload": payload,
            "hits": hits,
            "missing_ok": m_ok,
            "exact": exact,
        }

    total = len(ids)
    return {
        "total": total,
        "schema_valid": schema_valid,
        "quote_valid": quote_valid,
        "label_hits": label_hits,
        "missing_ok": missing_ok,
        "exact_matches": exact_matches,
        "schema_pct": (schema_valid / total * 100) if total else 0.0,
        "quote_pct": (quote_valid / total * 100) if total else 0.0,
        "exact_pct": (exact_matches / total * 100) if total else 0.0,
        "cases": cases,
    }


def _fmt_ratio(count: int, total: int) -> str:
    pct = (count / total * 100) if total else 0.0
    return f"{count}/{total} ({pct:.0f}%)"


def print_comparison(v1: dict[str, Any], v2: dict[str, Any], truth: dict[str, Any]) -> bool:
    total = v2["total"]
    print("| Chỉ số | v1 (zero-shot) | v2 (5-shot) | Chênh lệch (v2 - v1) |")
    print("|---|---:|---:|---:|")
    rows = [
        ("Đúng schema (ngưỡng ≥ 90%)", v1["schema_valid"], v2["schema_valid"]),
        ("`evidence_quote` nguyên văn", v1["quote_valid"], v2["quote_valid"]),
        ("Đúng `category`", v1["label_hits"]["category"], v2["label_hits"]["category"]),
        ("Đúng `severity`", v1["label_hits"]["severity"], v2["label_hits"]["severity"]),
        ("Đúng `component`", v1["label_hits"]["component"], v2["label_hits"]["component"]),
        ("Đúng `triage_action`", v1["label_hits"]["triage_action"], v2["label_hits"]["triage_action"]),
        ("Khớp cờ `missing_info`", v1["missing_ok"], v2["missing_ok"]),
        ("**Exact match trọn bộ 4 trường**", v1["exact_matches"], v2["exact_matches"]),
    ]
    for label, c1, c2 in rows:
        diff_pp = (c2 - c1) / total * 100 if total else 0.0
        sign = "+" if diff_pp > 0 else ""
        print(f"| {label} | {_fmt_ratio(c1, total)} | {_fmt_ratio(c2, total)} | {sign}{diff_pp:.0f} điểm % ({c2 - c1:+d}) |")

    print("\nChi tiết từng ca lệch:")
    any_diff = False
    for tid in sorted(truth):
        spec = truth[tid]
        r1 = v1["cases"][tid]
        r2 = v2["cases"][tid]
        if r1["exact"] and r2["exact"]:
            continue
        any_diff = True
        def _summary(res: dict[str, Any]) -> str:
            p = res["payload"]
            if p is None:
                return f"LỖI({'; '.join(res['errors'])})"
            bad = [f"{f}={p.get(f)} (chuẩn {spec[f]})" for f in LABEL_FIELDS if not res["hits"][f]]
            extra = []
            if not res["quote_ok"]:
                extra.append("quote sai")
            if not res["schema_ok"]:
                extra.append("schema sai")
            if not bad and not extra:
                return "ĐẠT"
            return ", ".join(bad + extra)

        print(f"- {tid}: v1=[{_summary(r1)}] | v2=[{_summary(r2)}]")
    if not any_diff:
        print("- Không có ca nào lệch.")

    gate_ok = v2["schema_pct"] >= 90.0 and v2["exact_matches"] > v1["exact_matches"]
    status = "ĐẠT CỔNG P02" if gate_ok else "CHƯA ĐẠT CỔNG P02"
    print(
        f"\nKết luận: {status} "
        f"(v2 đúng schema {v2['schema_pct']:.0f}%, exact match v1={v1['exact_matches']}/{total} -> v2={v2['exact_matches']}/{total})"
    )
    return gate_ok


def main(argv: list[str]) -> int:
    truth = json.loads((HERE / "ground-truth.json").read_text(encoding="utf-8"))
    if len(argv) == 2 and argv[0] == "--version":
        res = evaluate_version(argv[1], truth)
        print(
            f"Đúng schema: {_fmt_ratio(res['schema_valid'], res['total'])} | "
            f"quote nguyên văn: {_fmt_ratio(res['quote_valid'], res['total'])} | "
            f"exact match: {_fmt_ratio(res['exact_matches'], res['total'])}"
        )
        for tid, info in sorted(res["cases"].items()):
            if info["errors"]:
                print(f"  FAIL {tid}: {info['errors']}")
        return 0 if res["schema_pct"] >= 90.0 else 1

    if len(argv) == 3 and argv[0] == "--compare":
        v1 = evaluate_version(argv[1], truth)
        v2 = evaluate_version(argv[2], truth)
        return 0 if print_comparison(v1, v2, truth) else 1

    print("Cách dùng:")
    print("  python3 evaluate.py --version <thư_mục_outputs>")
    print("  python3 evaluate.py --compare <thư_mục_v1> <thư_mục_v2>")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
