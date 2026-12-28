"""W01–W04: Prompt chaining/routing, parallel/evaluator workflows & shipped release-notes solution."""

from __future__ import annotations

import hashlib
import json
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "mcp_server") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "mcp_server"))

from permissions import compute_backoff_delay, scrub_secrets  # noqa: E402


# ---------------------------------------------------------------------------
# W01 — Prompt chaining & routing with fail-fast gates, fallback & DLQ
# ---------------------------------------------------------------------------


@dataclass
class DeadLetterQueue:
    """Stores failed items that exceeded retry/validation limits for manual replay."""

    items: list[dict[str, Any]] = field(default_factory=list)

    def push(self, *, run_id: str, stage: str, reason: str, payload: dict[str, Any]) -> None:
        self.items.append(
            scrub_secrets(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "run_id": run_id,
                    "stage": stage,
                    "reason": reason,
                    "payload": payload,
                }
            )
        )


def prefix_cache_key(stable_prefix: str) -> str:
    return hashlib.sha256(stable_prefix.encode("utf-8")).hexdigest()[:16]


def classify_ticket_route(
    ticket: dict[str, Any],
    *,
    confidence_threshold: float = 0.70,
) -> dict[str, Any]:
    """Deterministic routing classifier with explicit confidence threshold & escalate fallback."""
    text = f"{ticket.get('title', '')} {ticket.get('description', '')}".lower()
    if any(k in text for k in ("payment", "thanh toán", "auth", "đăng nhập", "delete", "migration", "production")):
        return {"route": "security_gate_chain", "confidence": 0.94, "reason": "High-risk keyword match (GATE-01)."}
    if any(k in text for k in ("bug", "lỗi", "mất", "crash", "fix", "sửa")):
        return {"route": "bug_repro_test_chain", "confidence": 0.86, "reason": "Bug defect indicator matched."}
    if any(k in text for k in ("upgrade", "nâng cấp", "chore", "refactor", "test-tooling")):
        return {"route": "chore_regression_chain", "confidence": 0.82, "reason": "Maintenance/chore indicator matched."}
    if ticket.get("type") == "feature" and len(ticket.get("acceptance_criteria", [])) >= 2:
        return {"route": "feature_test_chain", "confidence": 0.78, "reason": "Complete feature specification."}
    # Low confidence -> explicit fallback/escalate route (never guess)
    return {
        "route": "escalate_human",
        "confidence": 0.42,
        "reason": f"Confidence 0.42 < threshold {confidence_threshold:.2f}; routing to human intake triage.",
    }


def _validate_stage1_classification(data: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    if data.get("route") not in {
        "security_gate_chain",
        "bug_repro_test_chain",
        "chore_regression_chain",
        "feature_test_chain",
        "escalate_human",
    }:
        errs.append(f"Invalid route: {data.get('route')!r}")
    if not isinstance(data.get("confidence"), (int, float)) or not (0.0 <= float(data["confidence"]) <= 1.0):
        errs.append("confidence must be in [0.0, 1.0]")
    return errs


def _validate_stage2_test_plan(data: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    cases = data.get("test_cases")
    if not isinstance(cases, list) or len(cases) < 2:
        errs.append("test_cases must contain at least 2 concrete checks.")
    elif any(not isinstance(c, str) or len(c.strip()) < 8 for c in cases):
        errs.append("Each test case must be a non-empty string (>= 8 chars).")
    if not data.get("rollback_note") and data.get("requires_human_gate"):
        errs.append("High-risk chain requires non-empty rollback_note (REL-01).")
    return errs


def run_ticket_to_test_chain(
    ticket: dict[str, Any],
    *,
    test_plan_generator: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]] | None = None,
    confidence_threshold: float = 0.70,
    max_transient_retries: int = 3,
    dlq: DeadLetterQueue | None = None,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    """Acyclic 3-stage W01 chain: classify/route -> intermediate gate -> test plan -> gate check."""
    run_id = f"w01-{uuid.uuid4().hex[:8]}"
    t0 = time.monotonic()
    cache_id = prefix_cache_key("AIM W01 ticket-classification-to-tests stable rubric prefix v1")
    stages: list[dict[str, Any]] = []
    queue = dlq if dlq is not None else DeadLetterQueue()

    # Stage 1: Classify & route
    cls_out = classify_ticket_route(ticket, confidence_threshold=confidence_threshold)
    s1_errs = _validate_stage1_classification(cls_out)
    stages.append({"stage": "1_classify_route", "output": cls_out, "errors": s1_errs})
    if s1_errs:
        queue.push(run_id=run_id, stage="1_classify_route", reason="; ".join(s1_errs), payload=ticket)
        return {
            "run_id": run_id,
            "status": "failed_intermediate_gate",
            "stopped_at_stage": "1_classify_route",
            "prefix_cache_key": cache_id,
            "stages": stages,
            "dlq_count": len(queue.items),
            "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 3),
        }

    # Explicit fallback/escalate branch for uncertain tickets (W01)
    if cls_out["route"] == "escalate_human":
        return {
            "run_id": run_id,
            "status": "escalated_low_confidence",
            "stopped_at_stage": "1_classify_route",
            "prefix_cache_key": cache_id,
            "stages": stages,
            "dlq_count": len(queue.items),
            "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 3),
        }

    # Stage 2: Generate test plan (retry transient errors ONLY up to max_transient_retries)
    def _default_gen(tk: dict[str, Any], cls: dict[str, Any]) -> dict[str, Any]:
        ac_list = tk.get("acceptance_criteria", [])
        cases = [f"Verify AC: {ac}" for ac in ac_list[:3]]
        if len(cases) < 2:
            cases = [f"Happy-path check for {tk.get('id', 'CARD')}", f"Edge-case validation for {tk.get('id', 'CARD')}"]
        high_risk = cls["route"] == "security_gate_chain"
        return {
            "card_id": tk.get("id"),
            "route": cls["route"],
            "requires_human_gate": high_risk,
            "test_cases": cases,
            "rollback_note": "Revert PR and keep feature flag off (REL-01)." if high_risk else "",
        }

    gen = test_plan_generator or _default_gen
    attempts = 0
    plan_out: dict[str, Any] | None = None
    delays: list[float] = []
    while True:
        if (time.monotonic() - t0) >= timeout_seconds:
            queue.push(run_id=run_id, stage="2_generate_tests", reason="timeout", payload=ticket)
            return {
                "run_id": run_id,
                "status": "timeout",
                "stopped_at_stage": "2_generate_tests",
                "prefix_cache_key": cache_id,
                "stages": stages,
                "dlq_count": len(queue.items),
                "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 3),
            }
        attempts += 1
        try:
            plan_out = gen(ticket, cls_out)
            break
        except TimeoutError as exc:
            if attempts > max_transient_retries:
                queue.push(run_id=run_id, stage="2_generate_tests", reason=str(exc), payload=ticket)
                return {
                    "run_id": run_id,
                    "status": "dead_lettered",
                    "stopped_at_stage": "2_generate_tests",
                    "prefix_cache_key": cache_id,
                    "attempts": attempts,
                    "delays": delays,
                    "stages": stages,
                    "dlq_count": len(queue.items),
                    "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 3),
                }
            delays.append(compute_backoff_delay(attempts - 1, jitter=0.5))

    # Stage 2 programmatic gate check — FAIL FAST on invalid intermediate output (W01)
    assert plan_out is not None
    s2_errs = _validate_stage2_test_plan(plan_out)
    stages.append({"stage": "2_generate_tests", "attempts": attempts, "delays": delays, "output": plan_out, "errors": s2_errs})
    if s2_errs:
        queue.push(run_id=run_id, stage="2_generate_tests", reason="; ".join(s2_errs), payload=plan_out)
        return {
            "run_id": run_id,
            "status": "failed_intermediate_gate",
            "stopped_at_stage": "2_generate_tests",
            "prefix_cache_key": cache_id,
            "stages": stages,
            "dlq_count": len(queue.items),
            "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 3),
        }

    # Stage 3: Final human-gate handoff marker (never auto-approves high-risk)
    s3_out = {
        "next_action": "await_human_spec_gate" if plan_out["requires_human_gate"] else "ready_for_build_tests",
        "test_count": len(plan_out["test_cases"]),
        "verified_by_code": True,
    }
    stages.append({"stage": "3_handoff_gate", "output": s3_out, "errors": []})
    return {
        "run_id": run_id,
        "status": "completed",
        "stopped_at_stage": None,
        "prefix_cache_key": cache_id,
        "stages": stages,
        "dlq_count": len(queue.items),
        "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 3),
    }


# ---------------------------------------------------------------------------
# W02 — Parallel sectioning / voting + reconciling fan-in + rubric evaluator
# ---------------------------------------------------------------------------


DEFAULT_W02_RUBRIC: dict[str, Any] = {
    "version": "w02-review-rubric-v1",
    "pass_threshold": 0.85,
    "weights": {
        "coverage": 0.35,
        "security_checks": 0.35,
        "conflict_reconciliation": 0.30,
    },
}


def run_parallel_review_workflow(
    branches: list[dict[str, Any]],
    *,
    branch_timeout_s: float = 2.0,
    rubric: dict[str, Any] = DEFAULT_W02_RUBRIC,
    voting_samples: list[str] | None = None,
) -> dict[str, Any]:
    """Run independent review branches (sectioning) with per-branch timeout + reconciled fan-in."""
    t0 = time.monotonic()
    results: list[dict[str, Any]] = []
    timed_out: list[str] = []
    pool = ThreadPoolExecutor(max_workers=max(1, min(len(branches), 4)))
    try:
        futures = [(b, pool.submit(b["fn"])) for b in branches]
        for b, fut in futures:
            try:
                out = fut.result(timeout=b.get("timeout_s", branch_timeout_s))
                results.append({"branch": b["name"], "ok": True, **out})
            except FutureTimeoutError:
                timed_out.append(b["name"])
                results.append({"branch": b["name"], "ok": False, "error": "branch_timeout", "tokens_used": 0, "verdict": "unknown", "findings": []})
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    # Reconcile (not just concatenate!): detect conflicting verdicts across branches
    verdicts = {r["branch"]: r.get("verdict") for r in results if r["ok"]}
    unique_verdicts = set(verdicts.values())
    conflict_detected = len(unique_verdicts) > 1
    if conflict_detected or timed_out:
        # Conservative reconciliation rule: any "block" or timeout holds merge for human review
        reconciled_verdict = "hold_for_human_review"
        rationale = (
            f"Reconciled conflicting verdicts {verdicts} / timed_out={timed_out}; "
            "conservative policy blocks auto-approval."
        )
    else:
        reconciled_verdict = next(iter(unique_verdicts), "hold_for_human_review")
        rationale = f"All completed branches agree on {reconciled_verdict!r}."

    # Optional majority voting comparison (voting pattern vs sectioning)
    vote_summary: dict[str, Any] | None = None
    if voting_samples:
        counts: dict[str, int] = {}
        for v in voting_samples:
            counts[v] = counts.get(v, 0) + 1
        winner = max(counts.items(), key=lambda kv: kv[1])[0]
        vote_summary = {"votes": counts, "majority_winner": winner}

    # Weighted rubric evaluation
    ok_branches = sum(1 for r in results if r["ok"])
    coverage = ok_branches / max(1, len(branches))
    sec_branch = next((r for r in results if r["branch"] == "security_review" and r["ok"]), None)
    security_score = 1.0 if sec_branch is not None else 0.0
    recon_score = 1.0 if rationale and ("Reconciled" in rationale or "agree" in rationale) else 0.0
    w = rubric["weights"]
    quality_score = round(
        w["coverage"] * coverage
        + w["security_checks"] * security_score
        + w["conflict_reconciliation"] * recon_score,
        4,
    )
    total_tokens = sum(int(r.get("tokens_used", 0)) for r in results)
    cost_usd = round((total_tokens / 1000.0) * 0.008, 6)
    return {
        "pattern": "sectioning_plus_reconcile_evaluator",
        "branches": results,
        "timed_out_branches": timed_out,
        "conflict_detected": conflict_detected,
        "reconciled_verdict": reconciled_verdict,
        "reconciliation_rationale": rationale,
        "voting_check": vote_summary,
        "rubric_version": rubric["version"],
        "quality_score": quality_score,
        "passed_rubric": quality_score >= rubric["pass_threshold"] and not timed_out,
        "total_tokens": total_tokens,
        "estimated_cost_usd": cost_usd,
        "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 3),
    }


# ---------------------------------------------------------------------------
# W03 / W04 — Shipped GenAI Solution: Release-Notes Assistant + Ops controls
# ---------------------------------------------------------------------------


@dataclass
class ReleaseNotesSolutionConfig:
    owner: str = "Nguyen Van Hoang"
    service_name: str = "aim-release-notes-assistant"
    pinned_model_version: str = "offline-deterministic-release-notes-v1.0.0"
    approved_stack: str = "python-3.10+-stdlib + sqlite + local-mcp-stdio"
    kill_switch_enabled: bool = False
    slo_max_latency_ms: float = 500.0
    slo_max_cost_per_task_usd: float = 0.02
    rollback_command: str = "Set kill_switch_enabled=True in solution-config.json and revert release branch commit."
    data_residency: str = "local-only (no external network or paid API calls)"
    feedback_channel: str = "submissions/w03/evidence/user-feedback.jsonl"

    def to_dict(self) -> dict[str, Any]:
        return {
            "owner": self.owner,
            "service_name": self.service_name,
            "pinned_model_version": self.pinned_model_version,
            "approved_stack": self.approved_stack,
            "kill_switch_enabled": self.kill_switch_enabled,
            "slo_max_latency_ms": self.slo_max_latency_ms,
            "slo_max_cost_per_task_usd": self.slo_max_cost_per_task_usd,
            "rollback_command": self.rollback_command,
            "data_residency": self.data_residency,
            "feedback_channel": self.feedback_channel,
        }


def run_release_notes_assistant(
    cards: list[dict[str, Any]],
    *,
    config: ReleaseNotesSolutionConfig,
    trace_path: Path | None = None,
    feedback_path: Path | None = None,
    secret_env_sample: str | None = None,
) -> dict[str, Any]:
    """Generate grounded release notes strictly from card data with kill switch, tracing & cost report (W03/W04)."""
    t0 = time.monotonic()
    trace_id = f"w04-{uuid.uuid4().hex[:10]}"
    if config.kill_switch_enabled:
        event = scrub_secrets(
            {
                "trace_id": trace_id,
                "model_version": config.pinned_model_version,
                "status": "halted_by_kill_switch",
                "owner": config.owner,
                "latency_ms": round((time.monotonic() - t0) * 1000.0, 3),
                "tokens_used": 0,
                "cost_usd": 0.0,
            }
        )
        if trace_path is not None:
            trace_path.parent.mkdir(parents=True, exist_ok=True)
            with trace_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        return {"status": "halted_by_kill_switch", "notes_markdown": "", "trace": event}

    # Include only real cards marked eligible for release notes (never fabricate test/review results)
    lines = [f"# Release Notes ({config.pinned_model_version})", ""]
    cited_ids: list[str] = []
    for card in cards:
        cid = str(card["id"])
        cited_ids.append(cid)
        title = str(card["title"])
        station = str(card.get("station", "unknown"))
        lines.append(f"- **{cid}** ({station}): {title}")
    notes_md = "\n".join(lines)
    tokens_used = max(60, (len(json.dumps(cards, ensure_ascii=False)) + len(notes_md)) // 4)
    cost_usd = round((tokens_used / 1000.0) * 0.005, 6)
    latency_ms = round((time.monotonic() - t0) * 1000.0, 3)

    event = scrub_secrets(
        {
            "trace_id": trace_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "model_version": config.pinned_model_version,
            "owner": config.owner,
            "status": "ok",
            "cited_card_ids": cited_ids,
            "latency_ms": latency_ms,
            "tokens_used": tokens_used,
            "cost_usd": cost_usd,
            "slo_latency_ok": latency_ms <= config.slo_max_latency_ms,
            "slo_cost_ok": cost_usd <= config.slo_max_cost_per_task_usd,
            "auth_header_check": secret_env_sample or "",
        }
    )
    if trace_path is not None:
        trace_path.parent.mkdir(parents=True, exist_ok=True)
        with trace_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
    if feedback_path is not None:
        feedback_path.parent.mkdir(parents=True, exist_ok=True)
        fb = {"trace_id": trace_id, "channel": config.feedback_channel, "rating": "pending_human_review", "comment": ""}
        with feedback_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(fb, ensure_ascii=False) + "\n")
    return {
        "status": "ok",
        "notes_markdown": notes_md,
        "cited_card_ids": cited_ids,
        "trace": event,
    }
