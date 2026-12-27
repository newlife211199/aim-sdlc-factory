"""Orchestrator-workers, routing, retries/circuit breaker & evaluator-optimizer (O01–O03, AG11–AG12)."""

from __future__ import annotations

import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "mcp_server") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "mcp_server"))

from permissions import compute_backoff_delay  # noqa: E402

TRANSIENT_CODES = frozenset({"429", "529", "500", "502", "503", "504", "timeout", "transient_error"})
PERMANENT_CODES = frozenset({"400", "401", "403", "404", "validation_error", "permission_deny", "permission_ask"})


def classify_error_code(code: str) -> str:
    if code in TRANSIENT_CODES:
        return "transient"
    if code in PERMANENT_CODES:
        return "permanent"
    return "permanent"  # fail-safe: do not blindly retry unknown errors


@dataclass
class CircuitBreaker:
    """Prevents cascading retries against a failing worker/tool (O02)."""

    failure_threshold: int = 2
    recovery_timeout_seconds: float = 30.0
    state: str = "closed"  # closed | open | half-open
    failure_count: int = 0
    opened_at: float | None = None

    def allow(self, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        if self.state == "closed":
            return True
        if self.state == "open":
            if self.opened_at is not None and (ts - self.opened_at) >= self.recovery_timeout_seconds:
                self.state = "half-open"
                return True
            return False
        return True  # half-open permits one probe

    def record_success(self) -> None:
        self.state = "closed"
        self.failure_count = 0
        self.opened_at = None

    def record_failure(self, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        self.failure_count += 1
        if self.state == "half-open" or self.failure_count >= self.failure_threshold:
            self.state = "open"
            self.opened_at = ts


class RetryBudget:
    """Caps extra retry calls per run (<= 20% of base calls) so retries never amplify outages."""

    def __init__(self, *, max_ratio: float = 0.20, min_allowance: int = 2) -> None:
        self.max_ratio = max_ratio
        self.min_allowance = min_allowance
        self.base_calls = 0
        self.retries_used = 0

    def register_base_call(self) -> None:
        self.base_calls += 1

    def can_retry(self) -> bool:
        cap = max(self.min_allowance, int(math.ceil(self.base_calls * self.max_ratio)))
        return self.retries_used < cap

    def consume_retry(self) -> None:
        self.retries_used += 1


def call_with_retry(
    fn: Callable[[], dict[str, Any]],
    *,
    breaker: CircuitBreaker,
    retry_budget: RetryBudget,
    max_retries: int = 2,
    idempotency_key: str | None = None,
    is_write: bool = False,
    retry_after: float | None = None,
) -> dict[str, Any]:
    """Retry ONLY transient errors on idempotent calls; never stack across layers."""
    retry_budget.register_base_call()
    if is_write and not idempotency_key:
        return {"ok": False, "error_code": "missing_idempotency_key", "error_class": "permanent", "attempts": 0, "delays": []}

    delays: list[float] = []
    attempts = 0
    while True:
        if not breaker.allow():
            return {"ok": False, "error_code": "circuit_open", "error_class": "transient", "attempts": attempts, "delays": delays}
        attempts += 1
        out = fn()
        if out.get("ok"):
            breaker.record_success()
            return {**out, "attempts": attempts, "delays": delays}
        code = str(out.get("error_code", "unknown"))
        err_class = classify_error_code(code)
        if err_class == "transient":
            breaker.record_failure()
        if err_class != "transient" or attempts > max_retries or not retry_budget.can_retry():
            return {**out, "error_class": err_class, "attempts": attempts, "delays": delays}
        delay = compute_backoff_delay(attempts - 1, retry_after=retry_after, jitter=0.75)
        delays.append(delay)
        retry_budget.consume_retry()


@dataclass
class GlobalBudget:
    max_workers: int = 3
    per_worker_timeout_s: float = 5.0
    per_worker_max_steps: int = 4
    max_total_tokens: int = 2000
    max_cost_usd: float = 0.05
    max_wall_seconds: float = 30.0


@dataclass
class WorkerResult:
    worker_id: str
    subtask: str
    ok: bool
    summary: str
    claims: list[dict[str, str]] = field(default_factory=list)
    tokens_used: int = 0
    steps_used: int = 0
    error: str = ""
    attempts: int = 1


class SimpleRouter:
    """Baseline O01 router: dispatches a request to exactly one specialist when simple suffices."""

    def route(self, text: str) -> str:
        low = text.lower()
        if any(k in low for k in ("standard", "spec-01", "gate-01", "test-01", "rel-01", "chuẩn")):
            return "standards"
        if any(k in low for k in ("risk", "rủi ro", "payment", "thanh toán", "auth", "đăng nhập", "security")):
            return "risk"
        return "board"


class OrchestratorWorkers:
    """Bounded fan-out orchestrator sharing one global budget with graceful degradation (O01, O02, AG11)."""

    def __init__(self, budget: GlobalBudget | None = None) -> None:
        self.budget = budget or GlobalBudget()

    def run(
        self,
        subtasks: list[dict[str, Any]],
        worker_fn: Callable[[dict[str, Any], int], WorkerResult],
        *,
        breaker_map: dict[str, CircuitBreaker] | None = None,
    ) -> dict[str, Any]:
        t0 = time.monotonic()
        capped_workers = max(1, min(self.budget.max_workers, len(subtasks), 4))
        tokens_used = 0
        results: list[WorkerResult] = []
        failed_subtasks: list[str] = []
        budget_status = "within_budget"

        with ThreadPoolExecutor(max_workers=capped_workers) as pool:
            futures: list[tuple[dict[str, Any], Any]] = []
            for st in subtasks:
                if (time.monotonic() - t0) >= self.budget.max_wall_seconds:
                    budget_status = "deadline_exhausted"
                    failed_subtasks.append(st["id"])
                    results.append(WorkerResult(st["worker"], st["id"], False, "", error="deadline_exhausted"))
                    continue
                if tokens_used >= self.budget.max_total_tokens:
                    budget_status = "token_budget_exhausted"
                    failed_subtasks.append(st["id"])
                    results.append(WorkerResult(st["worker"], st["id"], False, "", error="token_budget_exhausted"))
                    continue
                cb = (breaker_map or {}).get(st["worker"])
                if cb is not None and not cb.allow():
                    failed_subtasks.append(st["id"])
                    results.append(WorkerResult(st["worker"], st["id"], False, "", error="circuit_open"))
                    continue
                futures.append((st, pool.submit(worker_fn, st, self.budget.per_worker_max_steps)))

            for st, fut in futures:
                try:
                    wr = fut.result(timeout=self.budget.per_worker_timeout_s)
                    tokens_used += wr.tokens_used
                    if tokens_used > self.budget.max_total_tokens:
                        budget_status = "token_budget_exhausted"
                    if not wr.ok:
                        failed_subtasks.append(st["id"])
                        if breaker_map and st["worker"] in breaker_map:
                            breaker_map[st["worker"]].record_failure()
                    elif breaker_map and st["worker"] in breaker_map:
                        breaker_map[st["worker"]].record_success()
                    results.append(wr)
                except FutureTimeoutError:
                    failed_subtasks.append(st["id"])
                    if breaker_map and st["worker"] in breaker_map:
                        breaker_map[st["worker"]].record_failure()
                    results.append(
                        WorkerResult(st["worker"], st["id"], False, "", error="worker_timeout")
                    )

        # Synthesis uses ONLY claims present in worker outputs, and names failed subtasks explicitly (AG11)
        verified_claims = [
            {**c, "source_worker": wr.worker_id}
            for wr in results
            if wr.ok
            for c in wr.claims
        ]
        status = "complete" if not failed_subtasks and budget_status == "within_budget" else "partial_degraded"
        return {
            "status": status,
            "budget_status": budget_status,
            "fan_out_cap": capped_workers,
            "tokens_used": tokens_used,
            "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 3),
            "succeeded": [wr.subtask for wr in results if wr.ok],
            "failed_subtasks": failed_subtasks,
            "claims": verified_claims,
            "worker_results": [
                {
                    "worker_id": wr.worker_id,
                    "subtask": wr.subtask,
                    "ok": wr.ok,
                    "summary": wr.summary,
                    "tokens_used": wr.tokens_used,
                    "steps_used": wr.steps_used,
                    "error": wr.error,
                }
                for wr in results
            ],
        }


DEFAULT_RUBRIC_WEIGHTS: dict[str, float] = {
    "groundedness": 0.45,
    "completeness": 0.30,
    "failed_subtask_disclosure": 0.25,
}


def evaluate_synthesis(
    draft: dict[str, Any],
    worker_claims: list[dict[str, str]],
    failed_subtasks: list[str],
    *,
    weights: dict[str, float] = DEFAULT_RUBRIC_WEIGHTS,
) -> dict[str, Any]:
    """Independent rubric evaluator (separate from generator) verifying groundedness (O03, AG12)."""
    allowed_texts = {c["text"] for c in worker_claims}
    draft_claims = list(draft.get("claims", []))
    unsupported = [c for c in draft_claims if c not in allowed_texts]
    groundedness = 1.0 if not draft_claims and not worker_claims else (
        max(0.0, (len(draft_claims) - len(unsupported)) / max(1, len(draft_claims)))
    )
    covered = len({c for c in draft_claims if c in allowed_texts})
    completeness = 1.0 if not worker_claims else min(1.0, covered / len(allowed_texts))
    disclosed = set(draft.get("failed_subtasks_disclosed", []))
    disclosure = 1.0 if not failed_subtasks else len(disclosed & set(failed_subtasks)) / len(failed_subtasks)

    score = round(
        weights["groundedness"] * groundedness
        + weights["completeness"] * completeness
        + weights["failed_subtask_disclosure"] * disclosure,
        4,
    )
    feedback: list[str] = []
    if unsupported:
        feedback.append(f"Remove unsupported claims not present in worker outputs: {unsupported}")
    missing = sorted(allowed_texts - set(draft_claims))
    if missing:
        feedback.append(f"Include missing verified worker claims: {missing}")
    undisclosed = sorted(set(failed_subtasks) - disclosed)
    if undisclosed:
        feedback.append(f"Explicitly name failed subtasks: {undisclosed}")
    return {
        "score": score,
        "criteria": {
            "groundedness": round(groundedness, 4),
            "completeness": round(completeness, 4),
            "failed_subtask_disclosure": round(disclosure, 4),
        },
        "unsupported_claims": unsupported,
        "feedback": feedback,
        "evaluator_prompt_id": "m3-independent-rubric-evaluator-v1",
    }


def run_evaluator_optimizer(
    *,
    generator_fn: Callable[[int, list[str]], dict[str, Any]],
    worker_claims: list[dict[str, str]],
    failed_subtasks: list[str],
    threshold: float = 0.90,
    max_rounds: int = 3,
) -> dict[str, Any]:
    """Bounded evaluator-optimizer loop shipping best-so-far draft rather than last (O03, AG12)."""
    rounds: list[dict[str, Any]] = []
    best_draft: dict[str, Any] | None = None
    best_eval: dict[str, Any] | None = None
    feedback: list[str] = []
    last_score = -1.0

    for idx in range(1, max_rounds + 1):
        draft = generator_fn(idx, feedback)
        ev = evaluate_synthesis(draft, worker_claims, failed_subtasks)
        rounds.append({"round": idx, "draft": draft, "evaluation": ev})
        if best_eval is None or ev["score"] > best_eval["score"]:
            best_draft = draft
            best_eval = ev
        if ev["score"] >= threshold:
            break
        if ev["score"] <= last_score and idx > 1:
            break  # stop on no improvement (O03)
        last_score = ev["score"]
        feedback = ev["feedback"]

    return {
        "shipped_strategy": "best_so_far",
        "rounds_executed": len(rounds),
        "best_score": best_eval["score"] if best_eval else 0.0,
        "last_score": rounds[-1]["evaluation"]["score"] if rounds else 0.0,
        "best_draft": best_draft,
        "best_evaluation": best_eval,
        "history": rounds,
    }


def calibrate_evaluator(ratings: list[dict[str, Any]]) -> dict[str, Any]:
    """AG12: compute MAE and binary agreement vs 30–50 reference ratings."""
    if not ratings:
        raise ValueError("ratings must not be empty.")
    abs_errs: list[float] = []
    agree = 0
    for r in ratings:
        human = float(r["human_score"])
        auto = float(r["evaluator_score"])
        abs_errs.append(abs(human - auto))
        if (human >= 0.85) == (auto >= 0.85):
            agree += 1
    return {
        "sample_count": len(ratings),
        "mae": round(sum(abs_errs) / len(abs_errs), 4),
        "threshold_agreement": round(agree / len(ratings), 4),
    }
