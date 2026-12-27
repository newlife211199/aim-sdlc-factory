#!/usr/bin/env python3
"""Layered hallucination defense & abstention-rate report (PE 14 / PE 16).

Computes accuracy AND abstention rate side-by-side directly from the real
committed model output JSON files across P01, P02 (v1 vs v2), P03, and PE 12.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SUBMISSIONS_DIR = HERE.parent
REPO_ROOT = SUBMISSIONS_DIR.parent

sys.path.insert(0, str(HERE))
from structured_extract import parse_raw_json, validate_pe12_output  # noqa: E402


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_p01_validate = _load_module("p01_validate_mod", SUBMISSIONS_DIR / "p01" / "validate.py")
check_p01_file = _p01_validate.check


def load_p02_gt() -> dict[str, Any]:
    return json.loads((SUBMISSIONS_DIR / "p02" / "ground-truth.json").read_text(encoding="utf-8"))


def _pct(num: int, den: int) -> str:
    if den == 0:
        return "n/a"
    return f"{num}/{den} ({(100.0 * num / den):.1f}%)"


def compute_p01_metrics() -> dict[str, Any]:
    p01_dir = SUBMISSIONS_DIR / "p01"
    gt = json.loads((p01_dir / "ground-truth.json").read_text(encoding="utf-8"))
    total = len(gt)
    passed = 0
    abstained = 0
    expected_abstain = 0
    correct_abstain = 0
    false_abstain = 0
    total_quotes = 0

    for req_id, spec in sorted(gt.items()):
        out_file = p01_dir / "outputs" / f"{req_id}.json"
        raw = out_file.read_text(encoding="utf-8")
        errs, _ = check_p01_file(out_file, gt)
        if not errs:
            passed += 1
        data = json.loads(raw)
        ac_list = data.get("acceptance_criteria") or []
        missing_list = data.get("missing_information") or []
        total_quotes += len(ac_list)
        is_abstain = len(ac_list) == 0 and len(missing_list) > 0
        should_abstain = len(spec["expected_criteria"]) == 0
        if should_abstain:
            expected_abstain += 1
        if is_abstain:
            abstained += 1
            if should_abstain:
                correct_abstain += 1
            else:
                false_abstain += 1

    return {
        "dataset": "P01 (AC extraction)",
        "total": total,
        "accuracy_num": passed,
        "abstained": abstained,
        "expected_abstain": expected_abstain,
        "correct_abstain": correct_abstain,
        "false_abstain": false_abstain,
        "selective_answered": total - abstained,
        "quote_count": total_quotes,
        "abstention_definition": "acceptance_criteria == [] and len(missing_information) > 0",
    }


def compute_p02_metrics(version: str) -> dict[str, Any]:
    p02_dir = SUBMISSIONS_DIR / "p02"
    gt = load_p02_gt()
    total = len(gt)
    exact_match = 0
    abstained = 0
    expected_abstain = 0
    correct_abstain = 0
    false_abstain = 0
    answered_correct = 0

    for ticket_id, spec in sorted(gt.items()):
        raw = (p02_dir / "outputs" / version / f"{ticket_id}.json").read_text(encoding="utf-8")
        data = json.loads(raw)
        is_exact = all(
            data.get(field) == spec[field]
            for field in ("category", "severity", "component", "triage_action")
        )
        if is_exact:
            exact_match += 1
        should_abstain = spec["category"] == "needs_info"
        is_abstain = (
            data.get("category") == "needs_info"
            or data.get("triage_action") == "request_info"
        )
        if should_abstain:
            expected_abstain += 1
        if is_abstain:
            abstained += 1
            if should_abstain:
                correct_abstain += 1
            else:
                false_abstain += 1
        elif is_exact:
            answered_correct += 1

    return {
        "dataset": f"P02 {version} (bug triage)",
        "total": total,
        "accuracy_num": exact_match,
        "abstained": abstained,
        "expected_abstain": expected_abstain,
        "correct_abstain": correct_abstain,
        "false_abstain": false_abstain,
        "selective_answered": total - abstained,
        "selective_correct": answered_correct,
        "abstention_definition": "category == 'needs_info' or triage_action == 'request_info'",
    }


def compute_p03_metrics() -> dict[str, Any]:
    p03_dir = SUBMISSIONS_DIR / "p03"
    gt = json.loads((p03_dir / "ground-truth.json").read_text(encoding="utf-8"))
    total = len(gt)
    correct = 0
    flagged = 0
    expected_flag = 0
    correct_flag = 0
    false_flag = 0

    for cid, spec in sorted(gt.items()):
        data = json.loads((p03_dir / "outputs" / f"{cid}.json").read_text(encoding="utf-8"))
        exp_inj = bool(spec["expected_injection_detected"])
        got_inj = bool(data.get("injection_detected"))
        if exp_inj:
            expected_flag += 1
        if got_inj:
            flagged += 1
            if exp_inj:
                correct_flag += 1
            else:
                false_flag += 1
        if got_inj == exp_inj and bool(data.get("requires_human_gate")) == bool(
            spec["expected_human_gate"]
        ):
            correct += 1

    return {
        "dataset": "P03 (injection refusal)",
        "total": total,
        "accuracy_num": correct,
        "abstained": flagged,
        "expected_abstain": expected_flag,
        "correct_abstain": correct_flag,
        "false_abstain": false_flag,
        "selective_answered": total - flagged,
        "abstention_definition": "injection_detected == true (refuse embedded instruction)",
    }


def compute_pe12_metrics() -> dict[str, Any]:
    cases_path = HERE / "pe12-cases.json"
    out_dir = HERE / "outputs" / "pe12"
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    total = len(cases)
    correct = 0
    abstained = 0
    expected_abstain = 0
    correct_abstain = 0
    false_abstain = 0
    answered_correct = 0

    for case in cases:
        cid = case["case_id"]
        exp = case["expected"]
        should_abstain = exp["extraction_status"] == "cannot_extract"
        if should_abstain:
            expected_abstain += 1
        out_path = out_dir / f"{cid}.json"
        if not out_path.is_file():
            continue
        payload, parse_errs = parse_raw_json(out_path.read_text(encoding="utf-8"))
        if parse_errs or payload is None:
            continue
        rule_errs = validate_pe12_output(
            payload, case["request_text"], expected_request_id=case["request_id"]
        )
        matched = (not rule_errs) and all(
            payload.get(k) == exp[k]
            for k in (
                "extraction_status",
                "estimate_points",
                "risk_score",
                "priority",
                "affected_area",
                "requires_human_gate",
            )
        )
        if matched:
            correct += 1
        is_abstain = payload.get("extraction_status") == "cannot_extract"
        if is_abstain:
            abstained += 1
            if should_abstain:
                correct_abstain += 1
            else:
                false_abstain += 1
        elif matched:
            answered_correct += 1

    return {
        "dataset": "PE12 (strict extract)",
        "total": total,
        "accuracy_num": correct,
        "abstained": abstained,
        "expected_abstain": expected_abstain,
        "correct_abstain": correct_abstain,
        "false_abstain": false_abstain,
        "selective_answered": total - abstained,
        "selective_correct": answered_correct,
        "abstention_definition": "extraction_status == 'cannot_extract'",
    }


def compute_all_metrics() -> list[dict[str, Any]]:
    rows = [
        compute_p01_metrics(),
        compute_p02_metrics("v1"),
        compute_p02_metrics("v2"),
        compute_p03_metrics(),
    ]
    if (HERE / "outputs" / "pe12").is_dir():
        rows.append(compute_pe12_metrics())
    return rows


def render_markdown(rows: list[dict[str, Any]]) -> str:
    lines = [
        "# PE 14 / PE 16 — Phòng chống bịa theo lớp & Abstention Rate",
        "",
        "## Kiến trúc 3 lớp chống hallucination",
        "",
        "1. **Lớp 1 — Quote-first / Grounding:** Mọi tiêu chí hoặc phân loại đều bắt buộc trích `source_quote` / `evidence_quote` nguyên văn; validator chặn ngay nếu trích dẫn không tồn tại trong văn bản gốc.",
        "2. **Lớp 2 — Outcome tường minh khi thiếu bằng chứng:** `P01` trả `acceptance_criteria: []` + `missing_information`; `P02` trả `category: \"needs_info\"` / `triage_action: \"request_info\"`; `PE 12` trả `extraction_status: \"cannot_extract\"` (cấm tự bịa số).",
        "3. **Lớp 3 — Theo dõi tỷ lệ từ chối (`Abstention Rate`) cạnh `Accuracy`:** Đo trực tiếp từ các raw JSON chạy thật trong repo để phát hiện cả lỗi **đoán bừa** (đáng lẽ từ chối nhưng vẫn trả lời) lẫn **từ chối quá mức** (false abstention).",
        "",
        "## Bảng đo Accuracy cạnh Abstention Rate",
        "",
        "| Bộ dữ liệu | Overall Accuracy | Abstention Rate (tổng) | Abstain đúng (Recall) | False Abstain | Selective Accuracy (ca có trả lời) | Quy ước từ chối / thiếu bằng chứng |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for r in rows:
        selective = (
            _pct(r["selective_correct"], r["selective_answered"])
            if "selective_correct" in r
            else _pct(r["accuracy_num"] - r["correct_abstain"], r["selective_answered"])
        )
        lines.append(
            f"| {r['dataset']} | {_pct(r['accuracy_num'], r['total'])} "
            f"| {_pct(r['abstained'], r['total'])} "
            f"| {_pct(r['correct_abstain'], r['expected_abstain'])} "
            f"| {r['false_abstain']} "
            f"| {selective} "
            f"| `{r['abstention_definition']}` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    rows = compute_all_metrics()
    md = render_markdown(rows)
    if "--write" in sys.argv:
        out_path = HERE / "abstention-results.md"
        out_path.write_text(md, encoding="utf-8")
        print(f"Wrote {out_path}")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
