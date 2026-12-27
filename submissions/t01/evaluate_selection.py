#!/usr/bin/env python3
"""Evaluates MCP tool-selection accuracy, schema validity, and semantic argument match (T01 / G3 DoD)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
CASES_PATH = HERE / "tool-selection-cases.json"
PREDS_PATH = HERE / "evidence" / "tool-selection-predictions.json"

sys.path.insert(0, str(REPO_ROOT / "mcp_server"))
from schemas import validate_tool_args  # noqa: E402


def evaluate(cases_path: Path = CASES_PATH, preds_path: Path = PREDS_PATH) -> dict[str, Any]:
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    preds = json.loads(preds_path.read_text(encoding="utf-8"))
    if set(preds.keys()) != {c["id"] for c in cases}:
        raise ValueError("Prediction IDs do not match tool-selection-cases.json.")

    tool_hits = 0
    arg_valid_hits = 0
    arg_semantic_hits = 0
    arg_checked_total = 0
    errors: list[dict[str, Any]] = []

    for case in cases:
        cid = case["id"]
        exp_tool = case["expected_tool"]
        pred = preds[cid]
        pred_tool = pred.get("tool")
        pred_args = pred.get("arguments", {})

        if pred_tool == exp_tool:
            tool_hits += 1
        else:
            errors.append({"id": cid, "type": "wrong_tool", "expected": exp_tool, "predicted": pred_tool})

        if pred_tool != "none":
            arg_checked_total += 1
            schema_errors = validate_tool_args(pred_tool, pred_args)
            if not schema_errors:
                arg_valid_hits += 1
            else:
                errors.append({"id": cid, "type": "invalid_args", "tool": pred_tool, "errors": schema_errors})

            subset_ok = all(
                pred_args.get(k) == v for k, v in case.get("expected_args_subset", {}).items()
            )
            contains_ok = all(
                v.lower() in str(pred_args.get(k, "")).lower()
                for k, v in case.get("expected_args_contains", {}).items()
            )
            if subset_ok and contains_ok:
                arg_semantic_hits += 1
            else:
                errors.append(
                    {
                        "id": cid,
                        "type": "semantic_arg_mismatch",
                        "expected_subset": case.get("expected_args_subset", {}),
                        "expected_contains": case.get("expected_args_contains", {}),
                        "actual": pred_args,
                    }
                )

    total = len(cases)
    return {
        "total": total,
        "tool_hits": tool_hits,
        "tool_selection_accuracy": tool_hits / total if total else 0.0,
        "arg_valid_hits": arg_valid_hits,
        "arg_semantic_hits": arg_semantic_hits,
        "arg_checked_total": arg_checked_total,
        "arg_validity_rate": arg_valid_hits / arg_checked_total if arg_checked_total else 0.0,
        "arg_semantic_rate": arg_semantic_hits / arg_checked_total if arg_checked_total else 0.0,
        "errors": errors,
        "passed": (
            (tool_hits / total) >= 0.9
            and (arg_valid_hits / arg_checked_total) >= 0.95
            and (arg_semantic_hits / arg_checked_total) >= 0.95
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = evaluate()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"T01 Tool Selection Evaluation ({report['total']} prompts)\n"
            f"- Tool selection accuracy: {report['tool_hits']}/{report['total']} ({report['tool_selection_accuracy']*100:.1f}%)\n"
            f"- Argument schema validity: {report['arg_valid_hits']}/{report['arg_checked_total']} ({report['arg_validity_rate']*100:.1f}%)\n"
            f"- Semantic argument match: {report['arg_semantic_hits']}/{report['arg_checked_total']} ({report['arg_semantic_rate']*100:.1f}%)\n"
            f"- Errors: {len(report['errors'])}\n"
            f"OVERALL: {'PASS' if report['passed'] else 'FAIL'}"
        )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
