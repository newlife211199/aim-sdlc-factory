"""W01–W04: Prompt chaining/routing, parallel/evaluator workflows & shipped release-notes solution."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
import unicodedata
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "mcp_server") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "mcp_server"))

from permissions import compute_backoff_delay, scrub_secrets  # noqa: E402

HIGH_RISK_ROUTE_RE = re.compile(
    r"(?<![A-Za-z0-9])("
    r"auth|authentication|payments?|billing|security|permissions?|"
    r"migrations?|delet(?:e|ed|es|ion)|production|passwords?|secrets?|credentials?|"
    r"thanh\s+toán|đăng\s+nhập|xác\s+thực|phân\s+quyền|bảo\s+mật|mật\s+khẩu|x[oó][aá]\s+dữ\s+liệu"
    r")(?![A-Za-z0-9])",
    re.I,
)


def _as_text(val: Any) -> str:
    if isinstance(val, str):
        return val
    if isinstance(val, (list, tuple)):
        return " ".join(str(x) for x in val)
    return "" if val is None else str(val)
BUG_ROUTE_RE = re.compile(r"(?<![A-Za-z0-9])(bug|crash|error|lỗi|mất|sửa\s+lỗi)(?![A-Za-z0-9])", re.I)
CHORE_ROUTE_RE = re.compile(r"(?<![A-Za-z0-9])(upgrade|chore|refactor|test-tooling|nâng\s+cấp)(?![A-Za-z0-9])", re.I)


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
    """Deterministic word-boundary router scanning title, description, affected_areas & constraints."""
    text_parts = [
        _as_text(ticket.get("title")),
        _as_text(ticket.get("description")),
        _as_text(ticket.get("user_value")),
        _as_text(ticket.get("acceptance_criteria")),
        _as_text(ticket.get("affected_areas")),
        _as_text(ticket.get("constraints")),
    ]
    text = unicodedata.normalize("NFC", " ".join(text_parts))
    if HIGH_RISK_ROUTE_RE.search(text):
        return {"route": "security_gate_chain", "confidence": 0.94, "reason": "High-risk keyword match (GATE-01)."}
    if BUG_ROUTE_RE.search(text) or ticket.get("type") == "bug":
        return {"route": "bug_repro_test_chain", "confidence": 0.86, "reason": "Bug defect indicator matched."}
    if CHORE_ROUTE_RE.search(text) or ticket.get("type") == "chore":
        return {"route": "chore_regression_chain", "confidence": 0.82, "reason": "Maintenance/chore indicator matched."}
    if ticket.get("type") == "feature" and len(ticket.get("acceptance_criteria", [])) >= 2:
        return {"route": "feature_test_chain", "confidence": 0.78, "reason": "Complete feature specification."}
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


def _validate_stage2_test_plan(
    data: Any,
    *,
    expected_high_risk: bool,
    expected_route: str = "",
    expected_card_id: str | None = None,
) -> list[str]:
    """Bind validation strictly to Stage-1 route & card_id — generator can NEVER downgrade gates."""
    if not isinstance(data, dict):
        return ["Stage 2 output must be a JSON object."]
    errs: list[str] = []
    if expected_route and data.get("route") is not None and data.get("route") != expected_route:
        errs.append(f"Route mismatch: expected {expected_route!r}, got {data.get('route')!r}.")
    if expected_card_id is not None and data.get("card_id") is not None and data.get("card_id") != expected_card_id:
        errs.append(f"card_id mismatch: expected {expected_card_id!r}, got {data.get('card_id')!r}.")
    cases = data.get("test_cases")
    if not isinstance(cases, list) or len(cases) < 2:
        errs.append("test_cases must contain at least 2 concrete checks.")
    elif any(not isinstance(c, str) or len(c.strip()) < 8 for c in cases):
        errs.append("Each test case must be a non-empty string (>= 8 chars).")
    elif len({c.strip().lower() for c in cases}) < 2:
        errs.append("test_cases must contain at least 2 distinct checks.")
    if expected_high_risk:
        if data.get("requires_human_gate") is not True:
            errs.append("High-risk route requires requires_human_gate=True (GATE-01 cannot be downgraded).")
        rb = data.get("rollback_note")
        if not isinstance(rb, str) or not rb.strip():
            errs.append("High-risk chain requires non-empty string rollback_note (REL-01).")
    return errs


def run_ticket_to_test_chain(
    ticket: dict[str, Any],
    *,
    test_plan_generator: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]] | None = None,
    confidence_threshold: float = 0.70,
    max_transient_retries: int = 3,
    dlq: DeadLetterQueue | None = None,
    timeout_seconds: float = 10.0,
    sleep_fn: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Acyclic 3-stage W01 chain: classify/route -> intermediate gate -> handoff gate."""
    run_id = f"w01-{uuid.uuid4().hex[:8]}"
    t0 = time.monotonic()
    sleeper = sleep_fn or (lambda _s: None)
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

    # Enforce confidence threshold strictly in controller (W01-COR-01)
    if cls_out["route"] == "escalate_human" or float(cls_out["confidence"]) < confidence_threshold:
        return {
            "run_id": run_id,
            "status": "escalated_low_confidence",
            "stopped_at_stage": "1_classify_route",
            "prefix_cache_key": cache_id,
            "stages": stages,
            "dlq_count": len(queue.items),
            "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 3),
        }

    expected_high_risk = cls_out["route"] == "security_gate_chain"

    # Stage 2: Generate test plan with per-call wall-clock timeout & transient vs permanent classification
    def _default_gen(tk: dict[str, Any], cls: dict[str, Any]) -> dict[str, Any]:
        ac_list = tk.get("acceptance_criteria", [])
        cases = [f"Verify AC: {ac}" for ac in ac_list[:3]]
        if len(cases) < 2:
            cases = [f"Happy-path check for {tk.get('id', 'CARD')}", f"Edge-case validation for {tk.get('id', 'CARD')}"]
        return {
            "card_id": tk.get("id"),
            "route": cls["route"],
            "requires_human_gate": expected_high_risk,
            "test_cases": cases,
            "rollback_note": "Revert PR and keep feature flag off (REL-01)." if expected_high_risk else "",
        }

    gen = test_plan_generator or _default_gen
    attempts = 0
    plan_out: dict[str, Any] | None = None
    delays: list[float] = []
    while True:
        remaining = timeout_seconds - (time.monotonic() - t0)
        if remaining <= 0:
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
        pool = ThreadPoolExecutor(max_workers=1)
        try:
            fut = pool.submit(gen, ticket, cls_out)
            done, _ = wait([fut], timeout=remaining)
            if not done:
                raise TimeoutError("stage wall-clock timeout exceeded")
            plan_out = fut.result()
            break
        except (TimeoutError, ConnectionError) as exc:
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
            delay = compute_backoff_delay(attempts - 1, jitter=0.5)
            delays.append(delay)
            sleeper(delay)
        except Exception as exc:
            # Non-transient error -> fail fast straight to DLQ with attempts=1 (W01-COR-02)
            queue.push(run_id=run_id, stage="2_generate_tests", reason=f"permanent:{type(exc).__name__}:{exc}", payload=ticket)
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
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    assert plan_out is not None
    s2_errs = _validate_stage2_test_plan(
        plan_out,
        expected_high_risk=expected_high_risk,
        expected_route=cls_out["route"],
        expected_card_id=ticket.get("id"),
    )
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

    # Stage 3 driven strictly by Stage-1 route, never generator self-report
    s3_out = {
        "next_action": "await_human_spec_gate" if expected_high_risk else "ready_for_build_tests",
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
    "version": "w02-review-rubric-v2",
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
    voting_callables: list[Callable[[], dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Run independent review branches (sectioning) with per-branch deadlines, exception isolation & real voting."""
    names = [str(b["name"]) for b in branches]
    if len(set(names)) != len(names):
        raise ValueError(f"Duplicate branch names are not allowed: {names}")

    t0 = time.monotonic()
    results: list[dict[str, Any]] = []
    timed_out: list[str] = []
    errored: list[str] = []
    pool = ThreadPoolExecutor(max_workers=max(1, min(len(branches), 4)))
    in_flight: dict[Any, tuple[dict[str, Any], float]] = {}
    try:
        for b in branches:
            deadline = t0 + float(b.get("timeout_s", branch_timeout_s))
            fut = pool.submit(b["fn"])
            in_flight[fut] = (b, deadline)

        while in_flight:
            now = time.monotonic()
            next_deadline = min(d for _, d in in_flight.values())
            wait_s = max(0.0, next_deadline - now)
            done, _ = wait(list(in_flight.keys()), timeout=wait_s, return_when=FIRST_COMPLETED)
            for fut in done:
                b, _ = in_flight.pop(fut)
                try:
                    out = fut.result()
                    results.append({"branch": b["name"], "ok": True, **out})
                except Exception as exc:
                    errored.append(b["name"])
                    results.append({"branch": b["name"], "ok": False, "error": f"{type(exc).__name__}: {exc}", "tokens_used": 0, "verdict": "error", "findings": []})
            now_after = time.monotonic()
            for fut, (b, deadline) in list(in_flight.items()):
                if now_after >= deadline:
                    fut.cancel()
                    in_flight.pop(fut)
                    timed_out.append(b["name"])
                    results.append({"branch": b["name"], "ok": False, "error": "branch_timeout", "tokens_used": 0, "verdict": "unknown", "findings": []})
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    # Reconcile verdicts conservatively — require explicit security_review == "approve" (W02-COR-01)
    verdicts = {r["branch"]: r.get("verdict") for r in results if r["ok"]}
    unique_verdicts = set(verdicts.values())
    conflict_detected = len(unique_verdicts) > 1
    sec_branch = next((r for r in results if r["branch"] == "security_review" and r["ok"]), None)
    sec_approved = sec_branch is not None and sec_branch.get("verdict") == "approve"

    reasons: list[str] = []
    if conflict_detected:
        reasons.append(f"conflicting verdicts {verdicts}")
    if timed_out:
        reasons.append(f"timed out branches {timed_out}")
    if errored:
        reasons.append(f"errored branches {errored}")
    if not sec_approved:
        reasons.append("security_review missing or did not approve")

    if reasons:
        reconciled_verdict = "hold_for_human_review"
        rationale = "Held for human review: " + "; ".join(reasons) + "."
    else:
        reconciled_verdict = "approve"
        rationale = f"All completed branches (including security_review) agree on 'approve'."

    # Real voting execution isolated in pool with timeout/exception protection & reconciled verdict
    vote_summary: dict[str, Any] | None = None
    voting_tokens = 0
    if voting_callables:
        counts: dict[str, int] = {}
        voter_errors = 0
        v_pool = ThreadPoolExecutor(max_workers=max(1, min(len(voting_callables), 4)))
        try:
            v_futs = [v_pool.submit(fn) for fn in voting_callables]
            done_v, not_done_v = wait(v_futs, timeout=branch_timeout_s)
            for vf in done_v:
                try:
                    v_out = vf.result()
                    v = str(v_out.get("verdict", "unknown"))
                    voting_tokens += int(v_out.get("tokens_used", 0))
                except Exception:
                    voter_errors += 1
                    v = "error"
                counts[v] = counts.get(v, 0) + 1
            for vf in not_done_v:
                vf.cancel()
                voter_errors += 1
                counts["timeout"] = counts.get("timeout", 0) + 1
        finally:
            v_pool.shutdown(wait=False, cancel_futures=True)
        top_votes = max(counts.values())
        winners = [k for k, cnt in counts.items() if cnt == top_votes]
        winner = winners[0] if len(winners) == 1 else "hold_for_human_review"
        vote_summary = {
            "votes": counts,
            "majority_winner": winner,
            "tie": len(winners) > 1,
            "errors": voter_errors,
            "tokens_used": voting_tokens,
        }
        if winner != "approve" or voter_errors > 0:
            reasons.append(f"voting result={winner!r} (errors={voter_errors})")
            reconciled_verdict = "hold_for_human_review"
            rationale = "Held for human review: " + "; ".join(reasons) + "."

    ok_branches = sum(1 for r in results if r["ok"])
    coverage = ok_branches / max(1, len(branches))
    security_score = 1.0 if sec_approved else 0.0
    voting_ok = vote_summary is None or (vote_summary["majority_winner"] == "approve" and vote_summary["errors"] == 0)
    if not timed_out and not errored and not conflict_detected and sec_approved and voting_ok:
        recon_score = 1.0
    elif (conflict_detected or not voting_ok) and reconciled_verdict == "hold_for_human_review" and not timed_out and not errored:
        recon_score = 0.85
    else:
        recon_score = 0.50 if (timed_out or errored) else 0.0

    w = rubric["weights"]
    quality_score = round(
        w["coverage"] * coverage
        + w["security_checks"] * security_score
        + w["conflict_reconciliation"] * recon_score,
        4,
    )
    total_tokens = sum(int(r.get("tokens_used", 0)) for r in results) + voting_tokens
    cost_usd = round((total_tokens / 1000.0) * 0.008, 6)
    return {
        "pattern": "sectioning_plus_reconcile_evaluator",
        "branches": results,
        "timed_out_branches": timed_out,
        "errored_branches": errored,
        "conflict_detected": conflict_detected,
        "security_approved": sec_approved,
        "reconciled_verdict": reconciled_verdict,
        "reconciliation_rationale": rationale,
        "voting_check": vote_summary,
        "rubric_version": rubric["version"],
        "quality_score": quality_score,
        "passed_rubric": quality_score >= rubric["pass_threshold"] and not timed_out and not errored and sec_approved and voting_ok,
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
    rollback_command: str = "Set kill_switch_enabled=true in solution-config.json and revert release branch commit."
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

    @classmethod
    def from_json(cls, path: Path) -> ReleaseNotesSolutionConfig:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("solution-config.json must be a JSON object.")
        unknown = sorted(set(raw.keys()) - set(cls.__dataclass_fields__.keys()))
        if unknown:
            raise ValueError(f"Unknown keys in solution-config.json (fail-closed): {unknown}")
        if "kill_switch_enabled" in raw and not isinstance(raw["kill_switch_enabled"], bool):
            raise ValueError("kill_switch_enabled must be a boolean.")
        for num_key in ("slo_max_latency_ms", "slo_max_cost_per_task_usd"):
            if num_key in raw and (isinstance(raw[num_key], bool) or not isinstance(raw[num_key], (int, float))):
                raise ValueError(f"{num_key} must be a number.")
        return cls(**raw)


def run_release_notes_assistant(
    cards: list[dict[str, Any]],
    *,
    config: ReleaseNotesSolutionConfig | None = None,
    config_path: Path | None = None,
    trace_path: Path | None = None,
    feedback_path: Path | None = None,
    secret_env_sample: str | None = None,
) -> dict[str, Any]:
    """Generate grounded release notes strictly from released cards with live kill switch & scrubbing (W03/W04)."""
    t0 = time.monotonic()
    cfg = ReleaseNotesSolutionConfig.from_json(config_path) if config_path is not None else (config or ReleaseNotesSolutionConfig())
    trace_id = f"w04-{uuid.uuid4().hex[:10]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    if cfg.kill_switch_enabled:
        latency_ms = round((time.monotonic() - t0) * 1000.0, 3)
        event = scrub_secrets(
            {
                "trace_id": trace_id,
                "timestamp": now_iso,
                "model_version": cfg.pinned_model_version,
                "owner": cfg.owner,
                "status": "halted_by_kill_switch",
                "cited_card_ids": [],
                "skipped_unreleased_ids": [],
                "latency_ms": latency_ms,
                "tokens_used": 0,
                "cost_usd": 0.0,
                "slo_latency_ok": latency_ms <= cfg.slo_max_latency_ms,
                "slo_cost_ok": True,
                "authorization_check": "[REDACTED]" if secret_env_sample else "",
            }
        )
        if trace_path is not None:
            trace_path.parent.mkdir(parents=True, exist_ok=True)
            with trace_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        return {"status": "halted_by_kill_switch", "notes_markdown": "", "cited_card_ids": [], "skipped_unreleased_ids": [], "trace": event}

    # Include ONLY cards actually in station == 'released' (fail-closed, no metadata override bypass)
    eligible = [c for c in cards if c.get("station") == "released"]
    skipped = [str(c["id"]) for c in cards if c not in eligible]

    lines = [f"# Release Notes ({cfg.pinned_model_version})", ""]
    cited_ids: list[str] = []
    if not eligible:
        lines.append("_No released cards eligible for release notes._")
    for card in eligible:
        cid = str(card["id"])
        cited_ids.append(cid)
        title = str(scrub_secrets(str(card["title"])))
        station = str(card.get("station", "unknown"))
        lines.append(f"- **{cid}** ({station}): {title}")

    # Scrub final markdown unconditionally so credentials in card titles never leak (W03-SEC-01)
    notes_md = str(scrub_secrets("\n".join(lines)))
    tokens_used = max(60, (len(json.dumps(eligible, ensure_ascii=False)) + len(notes_md)) // 4)
    cost_usd = round((tokens_used / 1000.0) * 0.005, 6)
    latency_ms = round((time.monotonic() - t0) * 1000.0, 3)

    event = scrub_secrets(
        {
            "trace_id": trace_id,
            "timestamp": now_iso,
            "model_version": cfg.pinned_model_version,
            "owner": cfg.owner,
            "status": "ok",
            "cited_card_ids": cited_ids,
            "skipped_unreleased_ids": skipped,
            "latency_ms": latency_ms,
            "tokens_used": tokens_used,
            "cost_usd": cost_usd,
            "slo_latency_ok": latency_ms <= cfg.slo_max_latency_ms,
            "slo_cost_ok": cost_usd <= cfg.slo_max_cost_per_task_usd,
            "authorization_check": "[REDACTED]" if secret_env_sample else "",
        }
    )
    if trace_path is not None:
        trace_path.parent.mkdir(parents=True, exist_ok=True)
        with trace_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
    if feedback_path is not None:
        feedback_path.parent.mkdir(parents=True, exist_ok=True)
        fb = {"trace_id": trace_id, "channel": cfg.feedback_channel, "rating": "pending_human_review", "comment": ""}
        with feedback_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(fb, ensure_ascii=False) + "\n")
    return {
        "status": "ok",
        "notes_markdown": notes_md,
        "cited_card_ids": cited_ids,
        "skipped_unreleased_ids": skipped,
        "trace": event,
    }
