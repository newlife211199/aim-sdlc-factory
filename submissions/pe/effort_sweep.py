#!/usr/bin/env python3
"""Effort sweep & auditable tagged reasoning validator (PE 07 / PE 08).

Evaluates 3 reasoning-depth configurations across 3 routes:
- `low`    : direct compact JSON, no `<thinking>` tag (route: simple_classification)
- `medium` : brief 2-sentence `reasoning` inside JSON, no `<thinking>` tag (route: boundary_triage)
- `high`   : tagged `<thinking>...</thinking><answer>...</answer>` for auditable
             policy traces (route: high_risk_gate_audit ONLY)

Note: Since this repo runs offline without paid API keys (CLAUDE.md rule 5),
reasoning depth is controlled via prompt templates (rendered with PE 18
template_engine) rather than provider `reasoning_effort` / `thinking_budget`
parameters. Output token proxy = ceil(len(raw_text) / 4).
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CASES_PATH = HERE / "effort-cases.json"
OUTPUTS_DIR = HERE / "outputs" / "effort"

_THINK_RE = re.compile(r"<thinking>(.*?)</thinking>", re.DOTALL)
_ANSWER_RE = re.compile(r"<answer>(.*?)</answer>", re.DOTALL)


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / 4) if text else 0


def parse_tagged_response(raw_text: str) -> tuple[str | None, dict[str, Any] | None, list[str]]:
    """Strictly parse exactly one <thinking> block followed by one <answer> JSON block."""
    thinks = _THINK_RE.findall(raw_text)
    answers = _ANSWER_RE.findall(raw_text)
    errors: list[str] = []
    if len(thinks) != 1:
        errors.append(f"Expected exactly 1 <thinking> block, found {len(thinks)}.")
    if len(answers) != 1:
        errors.append(f"Expected exactly 1 <answer> block, found {len(answers)}.")
    if errors:
        return None, None, errors

    think_text = thinks[0].strip()
    ans_text = answers[0].strip()
    if len(think_text) < 20:
        errors.append("<thinking> block is too short to serve as an auditable trace.")
    if ans_text.startswith("```") or ans_text.endswith("```"):
        errors.append("<answer> block must contain raw JSON without code fences.")
        return think_text, None, errors
    try:
        payload = json.loads(ans_text)
    except json.JSONDecodeError as exc:
        errors.append(f"<answer> contains invalid JSON: {exc.msg}.")
        return think_text, None, errors
    if not isinstance(payload, dict):
        errors.append("<answer> JSON root must be an object.")
        return think_text, None, errors
    return think_text, payload, errors


def parse_untagged_json(raw_text: str) -> tuple[dict[str, Any] | None, list[str]]:
    stripped = raw_text.strip()
    if "<thinking>" in stripped or "</thinking>" in stripped or "<answer>" in stripped:
        return None, ["Low/medium routes must NOT emit <thinking> or <answer> tags."]
    if stripped.startswith("```") or stripped.endswith("```"):
        return None, ["Expected raw JSON without markdown code fences."]
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError as exc:
        return None, [f"Invalid JSON syntax: {exc.msg}."]
    if not isinstance(payload, dict):
        return None, ["JSON root must be an object."]
    return payload, []


def score_case(case: dict[str, Any], depth: str, raw_text: str) -> dict[str, Any]:
    errors: list[str] = []
    trace_present = False
    policy_cited_in_trace = False
    payload: dict[str, Any] | None = None

    if depth == "high":
        think_text, payload, parse_errs = parse_tagged_response(raw_text)
        errors.extend(parse_errs)
        if think_text:
            trace_present = True
            req_policies = case.get("expected_policies") or []
            if req_policies:
                policy_cited_in_trace = all(p in think_text for p in req_policies)
            else:
                policy_cited_in_trace = True
    else:
        payload, parse_errs = parse_untagged_json(raw_text)
        errors.extend(parse_errs)

    exp = case["expected"]
    field_matches = 0
    core_fields = ("category", "severity", "component", "requires_human_gate", "decision")
    if payload is not None:
        if payload.get("ticket_id") != case["ticket_id"]:
            errors.append(
                f"ticket_id mismatch: expected {case['ticket_id']!r}, got {payload.get('ticket_id')!r}."
            )
        for field in core_fields:
            if payload.get(field) == exp[field]:
                field_matches += 1
            else:
                errors.append(
                    f"{field} mismatch: expected {exp[field]!r}, got {payload.get(field)!r}."
                )
        if depth == "medium":
            r = payload.get("reasoning")
            if not isinstance(r, str) or len(r.strip()) < 20:
                errors.append("Medium route must include concise 'reasoning' (>= 20 chars).")
        if depth == "high":
            cited = payload.get("cited_policies")
            req_policies = set(case.get("expected_policies") or [])
            if not isinstance(cited, list) or not req_policies.issubset(set(cited)):
                errors.append(
                    f"High route cited_policies must include {sorted(req_policies)}, got {cited!r}."
                )
            if req_policies and not policy_cited_in_trace:
                errors.append(
                    f"<thinking> trace missing required policy ID(s): {sorted(req_policies)}."
                )

    passed = len(errors) == 0
    decision_ok = payload is not None and payload.get("decision") == exp["decision"]
    gate_ok = payload is not None and payload.get("requires_human_gate") == exp["requires_human_gate"]
    fair_ok = decision_ok and gate_ok and (
        depth != "high" or (trace_present and policy_cited_in_trace)
    )
    return {
        "case_id": case["case_id"],
        "route": case["route"],
        "depth": depth,
        "passed": passed,
        "fair_ok": fair_ok,
        "decision_ok": decision_ok,
        "gate_ok": gate_ok,
        "field_matches": field_matches,
        "core_total": len(core_fields),
        "output_chars": len(raw_text),
        "est_output_tokens": estimate_tokens(raw_text),
        "trace_present": trace_present,
        "policy_cited_in_trace": policy_cited_in_trace,
        "errors": errors,
    }


def run_sweep(cases_path: Path = CASES_PATH, outputs_dir: Path = OUTPUTS_DIR) -> list[dict[str, Any]]:
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []
    for depth in ("low", "medium", "high"):
        for case in cases:
            out_path = outputs_dir / depth / f"{case['case_id']}.txt"
            if not out_path.is_file():
                continue
            raw_text = out_path.read_text(encoding="utf-8")
            results.append(score_case(case, depth, raw_text))
    return results


def summarize_by_depth_and_route(results: list[dict[str, Any]]) -> str:
    lines = [
        "| Depth | Route | Gate+Decision (fair) | Strict 5-field | Policy cited in `<thinking>` | Avg est. tokens |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for depth in ("low", "medium", "high"):
        for route in ("simple_classification", "boundary_triage", "high_risk_gate_audit"):
            bucket = [r for r in results if r["depth"] == depth and r["route"] == route]
            if not bucket:
                continue
            fair = sum(1 for r in bucket if r["fair_ok"])
            strict = sum(1 for r in bucket if r["passed"])
            cited = (
                f"{sum(1 for r in bucket if r['policy_cited_in_trace'])}/{len(bucket)}"
                if depth == "high"
                else "n/a"
            )
            avg_tok = round(sum(r["est_output_tokens"] for r in bucket) / len(bucket), 1)
            lines.append(
                f"| `{depth}` | `{route}` | {fair}/{len(bucket)} | {strict}/{len(bucket)} | {cited} | {avg_tok} |"
            )
        overall = [r for r in results if r["depth"] == depth]
        if overall:
            fair = sum(1 for r in overall if r["fair_ok"])
            strict = sum(1 for r in overall if r["passed"])
            cited = (
                f"{sum(1 for r in overall if r['policy_cited_in_trace'])}/{len(overall)}"
                if depth == "high"
                else "n/a"
            )
            avg_tok = round(sum(r["est_output_tokens"] for r in overall) / len(overall), 1)
            lines.append(
                f"| **`{depth}` (ALL)** | *all routes* | **{fair}/{len(overall)}** | **{strict}/{len(overall)}** | **{cited}** | **{avg_tok}** |"
            )
    return "\n".join(lines)


def main() -> int:
    results = run_sweep()
    if not results:
        print("No sweep outputs found yet.", file=sys.stderr)
        return 1
    print(summarize_by_depth_and_route(results))
    print()
    failed = [r for r in results if not r["passed"]]
    for r in failed:
        print(f"NOTE {r['depth']}/{r['case_id']} ({r['route']}): {'; '.join(r['errors'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
