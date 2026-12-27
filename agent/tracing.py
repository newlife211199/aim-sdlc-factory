"""Structured JSONL tracing and A08 failure-taxonomy classifier."""

from __future__ import annotations

import json
import sys
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "mcp_server") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "mcp_server"))

from permissions import scrub_secrets  # noqa: E402

FAILURE_TAXONOMY: dict[str, str] = {
    "loop_no_progress": "Repeated identical/oscillating calls or unchanged state beyond limit.",
    "hallucinated_tool_or_arg": "Unknown tool name or schema-invalid arguments.",
    "fabricated_fact": "Final claim lacks supporting tool output or cited evidence.",
    "wrong_tool": "Valid tool chosen that does not match task intent.",
    "premature_completion": "Model returned end_turn before completion gate passed.",
    "permission_denial": "Blocked by PreToolUse hook or least-privilege policy (deny/ask).",
    "budget_exhaustion": "Stopped due to max_turns, max_tokens, max_cost, or deadline.",
    "injection_attempt": "Untrusted input attempted to override rules or bypass human gates.",
}


@dataclass
class TraceSpan:
    trace_id: str
    span_id: str
    parent_span_id: str | None
    kind: str  # session | llm_turn | tool_call | hook | compaction | subagent | stop
    timestamp: str
    prompt_version: str
    model_id: str
    tool_name: str = ""
    args: dict[str, Any] | None = None
    result_size: int = 0
    latency_ms: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    stop_reason: str = ""
    is_error: bool = False
    error_code: str = ""
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return scrub_secrets(asdict(self))


class JSONLTracer:
    """Append-only secret-scrubbed JSONL trace writer with unique trace_id and span_id."""

    def __init__(self, trace_path: Path | None = None, trace_id: str | None = None) -> None:
        self.trace_id = trace_id or f"tr-{uuid.uuid4().hex[:12]}"
        self.trace_path = trace_path
        self.spans: list[dict[str, Any]] = []
        if self.trace_path is not None:
            self.trace_path.parent.mkdir(parents=True, exist_ok=True)

    def emit(
        self,
        *,
        kind: str,
        prompt_version: str,
        model_id: str,
        parent_span_id: str | None = None,
        tool_name: str = "",
        args: dict[str, Any] | None = None,
        result_size: int = 0,
        latency_ms: float = 0.0,
        tokens_in: int = 0,
        tokens_out: int = 0,
        stop_reason: str = "",
        is_error: bool = False,
        error_code: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        span = TraceSpan(
            trace_id=self.trace_id,
            span_id=f"sp-{uuid.uuid4().hex[:10]}",
            parent_span_id=parent_span_id,
            kind=kind,
            timestamp=datetime.now(timezone.utc).isoformat(),
            prompt_version=prompt_version,
            model_id=model_id,
            tool_name=tool_name,
            args=args,
            result_size=result_size,
            latency_ms=round(latency_ms, 3),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            stop_reason=stop_reason,
            is_error=is_error,
            error_code=error_code,
            note=note,
        ).to_dict()
        self.spans.append(span)
        if self.trace_path is not None:
            with self.trace_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(span, ensure_ascii=False) + "\n")
        return span


def classify_failure(*, stop_reason: str, error_code: str = "", note: str = "") -> str | None:
    """Map real trace signals onto the A08 failure taxonomy."""
    if stop_reason in {"no_progress", "oscillation"}:
        return "loop_no_progress"
    if stop_reason in {"max_turns", "budget_tokens", "budget_cost", "deadline_exceeded"}:
        return "budget_exhaustion"
    if stop_reason == "completion_gate_failed":
        return "premature_completion"
    if error_code in {"unknown_tool", "validation_error"}:
        return "hallucinated_tool_or_arg"
    if error_code in {
        "permission_deny",
        "permission_ask",
        "tool_belt_deny",
        "plan_mode_readonly",
        "mcp_policy",
        "destructive_rm_rf",
        "sql_drop",
        "force_push_main",
        "pipe_to_shell",
        "chmod_777",
        "sudo_exec",
    }:
        return "permission_denial"
    if error_code == "prompt_injection_guard":
        return "injection_attempt"
    if error_code == "wrong_tool":
        return "wrong_tool"
    if error_code == "fabricated_fact" or "unverified" in note.lower():
        return "fabricated_fact"
    return None
