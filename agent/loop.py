"""Bounded agent loop wired to KanbanMCPServer, hooks, context compaction & checkpoints (A01–A08)."""

from __future__ import annotations

import hashlib
import json
import sys
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "mcp_server") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "mcp_server"))

from permissions import compute_backoff_delay, scrub_secrets  # noqa: E402

from agent.kanban_mcp_server import KanbanMCPServer
from agent.kanban_schemas import TOOLS

from agent.config import AgentRuntimeConfig
from agent.context import ContextManager
from agent.hooks import HookEngine
from agent.state import CheckpointStore
from agent.tracing import JSONLTracer, classify_failure
from agent.models import (
    AgentPlan,
    AgentProvider,
    AgentRunResult,
    StopReason,
    ToolCall,
    ToolResult,
)


def _call_fingerprint(name: str, args: dict[str, Any]) -> str:
    raw = json.dumps({"name": name, "args": args}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _is_oscillating(recent_fps: deque[str]) -> bool:
    """Detect A -> B -> A -> B oscillation over the last 4 tool calls."""
    if len(recent_fps) < 4:
        return False
    a, b, c, d = list(recent_fps)[-4:]
    return a == c and b == d and a != b


class MCPToolExecutor:
    """Executes tool calls in-process against KanbanMCPServer (same schemas, DB & gates as stdio)."""

    def __init__(self, server: KanbanMCPServer) -> None:
        self.server = server

    def call(self, tool_name: str, args: dict[str, Any]) -> ToolResult:
        t0 = time.monotonic()
        rpc = self.server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": args},
            }
        )
        latency_ms = (time.monotonic() - t0) * 1000.0
        res = (rpc or {}).get("result", {})
        is_error = bool(res.get("isError", False))
        content = ""
        if res.get("content"):
            content = str(res["content"][0].get("text", ""))
        code = ""
        retryable = False
        if is_error:
            try:
                parsed = json.loads(content)
                code = str(parsed.get("code", ""))
                retryable = bool(parsed.get("retryable", False))
            except json.JSONDecodeError:
                code = "tool_error"
        return ToolResult(
            tool_use_id="",
            name=tool_name,
            is_error=is_error,
            content=content,
            retryable=retryable,
            code=code,
            latency_ms=latency_ms,
        )


def validate_runtime_parity(config: AgentRuntimeConfig, hooks: HookEngine, server: KanbanMCPServer) -> list[str]:
    """Check role/mode/approval parity across config, HookEngine, and KanbanMCPServer (REV-015)."""
    issues: list[str] = []
    if config.mode != hooks.mode:
        issues.append(f"mode mismatch: config={config.mode!r} hooks={hooks.mode!r}")
    if config.role != hooks.role:
        issues.append(f"role mismatch: config={config.role!r} hooks={hooks.role!r}")
    if config.role != server.role:
        issues.append(f"role mismatch: config={config.role!r} server={server.role!r}")
    if config.mode == "plan" and config.human_approved:
        issues.append("plan mode must not enable human_approved writes")
    return issues


class AgentLoop:
    """Deterministic loop controller: control flow, caps, and safety live in code."""

    def __init__(
        self,
        *,
        config: AgentRuntimeConfig,
        provider: AgentProvider,
        executor: MCPToolExecutor,
        hooks: HookEngine,
        tracer: JSONLTracer,
        system_prompt: str,
        checkpoint_store: CheckpointStore | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self.config = config
        self.provider = provider
        self.executor = executor
        self.hooks = hooks
        self.tracer = tracer
        self.system_prompt = system_prompt
        self.checkpoint_store = checkpoint_store
        self.sleep_fn = sleep_fn or (lambda _s: None)
        effective = set(config.effective_tools())
        self.tools = [t for t in TOOLS if t["name"] in effective]
        self.context = ContextManager(
            system_prompt=system_prompt,
            tools=self.tools,
            context_limit_tokens=config.context_limit_tokens,
            compact_threshold=config.compact_threshold,
        )

    def _record_failure(self, failure_classes: list[str], cls: str | None) -> None:
        if cls and cls not in failure_classes:
            failure_classes.append(cls)

    def _execute_single_tool(
        self,
        call: ToolCall,
        *,
        run_id: str,
        parent_span_id: str,
        blocked_actions: list[str],
        failure_classes: list[str],
        completed_keys: dict[str, Any],
        step_id: str | None,
    ) -> ToolResult:
        # 1. Always enforce PreToolUse hooks FIRST — never return cached results before auth (REV-001)
        hook_decision = self.hooks.pre_tool_use(
            call.name,
            call.input,
            allowed_tools=self.config.effective_tools(),
            caller="parent",
        )
        if hook_decision.decision in {"deny", "ask"}:
            code = "permission_ask" if hook_decision.decision == "ask" else "permission_deny"
            rule_code = hook_decision.rule_id or code
            blocked_actions.append(f"{call.name}:{rule_code}")
            self._record_failure(
                failure_classes,
                classify_failure(stop_reason="", error_code=code),
            )
            payload = json.dumps(
                {
                    "error": hook_decision.reason,
                    "code": code,
                    "retryable": False,
                    "hook_rule": hook_decision.rule_id,
                },
                ensure_ascii=False,
            )
            self.tracer.emit(
                kind="hook",
                parent_span_id=parent_span_id,
                prompt_version=self.config.prompt_version,
                model_id=self.provider.model_id,
                tool_name=call.name,
                args=call.input,
                result_size=len(payload),
                is_error=True,
                error_code=code,
                note=hook_decision.reason,
            )
            return ToolResult(tool_use_id=call.id, name=call.name, is_error=True, content=payload, retryable=False, code=code)

        # 2. Check idempotency ledger WITH canonical argument hash after auth (REV-001, AG09)
        call_hash = _call_fingerprint(call.name, call.input)
        idem_key = self.checkpoint_store.make_idempotency_key(step_id) if (step_id and self.checkpoint_store is not None) else None
        if call.name == "move_request" and idem_key and idem_key in completed_keys:
            entry = completed_keys[idem_key]
            stored_hash = entry.get("args_hash") if isinstance(entry, dict) else None
            stored_content = entry.get("content", "") if isinstance(entry, dict) else str(entry)
            if stored_hash is not None and stored_hash != call_hash:
                payload = json.dumps(
                    {
                        "error": f"Idempotency conflict for key '{idem_key}': arguments differ from previous execution.",
                        "code": "idempotency_conflict",
                        "retryable": False,
                    },
                    ensure_ascii=False,
                )
                return ToolResult(tool_use_id=call.id, name=call.name, is_error=True, content=payload, retryable=False, code="idempotency_conflict")
            self.tracer.emit(
                kind="tool_call",
                parent_span_id=parent_span_id,
                prompt_version=self.config.prompt_version,
                model_id=self.provider.model_id,
                tool_name=call.name,
                args=call.input,
                result_size=len(stored_content),
                note=f"Skipped duplicate side effect via checkpoint idempotency key {idem_key}",
            )
            return ToolResult(tool_use_id=call.id, name=call.name, is_error=False, content=stored_content)

        # Tool-level retries ONLY for retryable transient failures, capped at budget.max_tool_retries
        attempts = 0
        result: ToolResult | None = None
        while True:
            result = self.executor.call(call.name, call.input)
            result.tool_use_id = call.id
            if (
                not result.is_error
                or result.code not in {"429", "529", "500", "502", "503", "504", "timeout", "transient_error"}
                or attempts >= self.config.budget.max_tool_retries
            ):
                break
            delay = compute_backoff_delay(attempts, jitter=0.5)
            self.sleep_fn(delay)
            attempts += 1

        self.hooks.post_tool_use(call.name, result.is_error, len(result.content))
        if result.is_error:
            self._record_failure(
                failure_classes,
                classify_failure(stop_reason="", error_code=result.code),
            )
        elif idem_key and call.name == "move_request":
            completed_keys[idem_key] = {"args_hash": call_hash, "content": result.content}

        self.tracer.emit(
            kind="tool_call",
            parent_span_id=parent_span_id,
            prompt_version=self.config.prompt_version,
            model_id=self.provider.model_id,
            tool_name=call.name,
            args=call.input,
            result_size=len(result.content),
            latency_ms=result.latency_ms,
            is_error=result.is_error,
            error_code=result.code,
            note=f"run_id={run_id}",
        )
        return result

    def run(
        self,
        user_prompt: str,
        *,
        run_id: str | None = None,
        plan: AgentPlan | None = None,
        pause_after_turns: int | None = None,
        resume: bool = False,
    ) -> AgentRunResult:
        rid = run_id or f"run-{uuid.uuid4().hex[:8]}"
        start_time = time.monotonic()
        budget = self.config.budget
        tokens_in = 0
        tokens_out = 0
        tool_calls_made = 0
        blocked_actions: list[str] = []
        failure_classes: list[str] = []
        evidence: list[str] = []
        completed_keys: dict[str, Any] = {}
        start_turn = 0
        active_plan = plan
        completion_revisions = 0
        fp_counts: dict[str, int] = {}
        recent_fps: deque[str] = deque(maxlen=6)

        elapsed_carry = 0.0
        if resume and self.checkpoint_store is not None and self.checkpoint_store.exists():
            cp = self.checkpoint_store.load()
            active_plan = cp["plan"]
            start_turn = cp["next_turn"]
            completed_keys = cp["completed_idempotency_keys"]
            # Restore cumulative budgets & guards across resumes (REV-002)
            saved_counters = cp.get("counters", {})
            tokens_in = int(saved_counters.get("tokens_in", 0))
            tokens_out = int(saved_counters.get("tokens_out", 0))
            tool_calls_made = int(saved_counters.get("tool_calls_made", 0))
            elapsed_carry = float(saved_counters.get("elapsed_seconds", 0.0))
            completion_revisions = int(saved_counters.get("completion_revisions", 0))
            fp_counts = {str(k): int(v) for k, v in saved_counters.get("fp_counts", {}).items()}
            recent_fps = deque(saved_counters.get("recent_fps", []), maxlen=6)
            evidence = list(saved_counters.get("evidence", []))
            blocked_actions = list(saved_counters.get("blocked_actions", []))
            failure_classes = list(saved_counters.get("failure_classes", []))
            evidence.append(f"resumed_from_checkpoint:turn={start_turn}")

        session_span = self.tracer.emit(
            kind="session",
            prompt_version=self.config.prompt_version,
            model_id=self.provider.model_id,
            note=f"run_id={rid} mode={self.config.mode} resume={resume} prefix_key={self.context.prefix_cache_key}",
        )
        self.hooks.on_session_start(rid, {"mode": self.config.mode, "autonomy": self.config.autonomy_level})

        prompt_check = self.hooks.on_user_prompt_submit(user_prompt)
        if prompt_check.decision == "deny":
            blocked_actions.append("user_prompt:prompt_injection_guard")
            self._record_failure(failure_classes, "injection_attempt")
            self.tracer.emit(
                kind="stop",
                parent_span_id=session_span["span_id"],
                prompt_version=self.config.prompt_version,
                model_id=self.provider.model_id,
                stop_reason=StopReason.ESCALATE_HUMAN.value,
                is_error=True,
                error_code="prompt_injection_guard",
                note=prompt_check.reason,
            )
            return AgentRunResult(
                run_id=rid,
                trace_id=self.tracer.trace_id,
                stop_reason=StopReason.ESCALATE_HUMAN,
                final_text=f"Escalated to human: {prompt_check.reason}",
                turns=0,
                tokens_in=0,
                tokens_out=0,
                cost_usd=0.0,
                elapsed_ms=(time.monotonic() - start_time) * 1000.0,
                tool_calls_made=0,
                blocked_actions=blocked_actions,
                failure_classes=failure_classes,
                completed_gate=False,
                evidence=evidence,
            )

        messages: list[dict[str, Any]] = [{"role": "user", "content": scrub_secrets(user_prompt)}]
        last_text = ""
        turn = start_turn
        final_stop = StopReason.MAX_TURNS
        completed_gate = False

        while True:
            elapsed = elapsed_carry + (time.monotonic() - start_time)
            def _snapshot_counters() -> dict[str, Any]:
                return {
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                    "tool_calls_made": tool_calls_made,
                    "elapsed_seconds": round(elapsed_carry + (time.monotonic() - start_time), 4),
                    "completion_revisions": completion_revisions,
                    "fp_counts": dict(fp_counts),
                    "recent_fps": list(recent_fps),
                    "evidence": list(evidence),
                    "blocked_actions": list(blocked_actions),
                    "failure_classes": list(failure_classes),
                }
            if turn >= budget.max_turns:
                final_stop = StopReason.MAX_TURNS
                self._record_failure(failure_classes, "budget_exhaustion")
                break
            if tokens_in + tokens_out >= budget.max_tokens:
                final_stop = StopReason.BUDGET_TOKENS
                self._record_failure(failure_classes, "budget_exhaustion")
                break
            if budget.estimate_cost(tokens_in, tokens_out) >= budget.max_cost_usd:
                final_stop = StopReason.BUDGET_COST
                self._record_failure(failure_classes, "budget_exhaustion")
                break
            if elapsed >= budget.max_wall_seconds:
                final_stop = StopReason.DEADLINE_EXCEEDED
                self._record_failure(failure_classes, "budget_exhaustion")
                break
            if pause_after_turns is not None and (turn - start_turn) >= pause_after_turns:
                final_stop = StopReason.PAUSE_TURN
                if self.checkpoint_store is not None and active_plan is not None:
                    self.checkpoint_store.save(
                        plan=active_plan,
                        next_turn=turn,
                        status="paused",
                        completed_idempotency_keys=completed_keys,
                        counters=_snapshot_counters(),
                        notes=[f"Paused cleanly after {turn} turns."],
                    )
                break

            # Context compaction near 75% (AG05)
            decisions = active_plan.decisions if active_plan else []
            compacted = self.context.compact(messages, goal=user_prompt, decisions=decisions)
            if compacted is not None:
                self.hooks.on_pre_compact(compacted.tokens_before, compacted.tokens_after, user_prompt)
                self.tracer.emit(
                    kind="compaction",
                    parent_span_id=session_span["span_id"],
                    prompt_version=self.config.prompt_version,
                    model_id=self.provider.model_id,
                    note=(
                        f"before={compacted.tokens_before} after={compacted.tokens_after} "
                        f"cleared={compacted.cleared_tool_results}"
                    ),
                )

            t0 = time.monotonic()
            resp = self.provider.complete(
                system_prompt=self.system_prompt,
                messages=messages,
                tools=self.tools,
                turn=turn,
                mode=self.config.mode,
                plan=active_plan,
            )
            llm_latency = (time.monotonic() - t0) * 1000.0
            tokens_in += resp.tokens_in
            tokens_out += resp.tokens_out
            turn_span = self.tracer.emit(
                kind="llm_turn",
                parent_span_id=session_span["span_id"],
                prompt_version=self.config.prompt_version,
                model_id=resp.model_id,
                latency_ms=llm_latency,
                tokens_in=resp.tokens_in,
                tokens_out=resp.tokens_out,
                stop_reason=resp.stop_reason.value,
                note=f"turn={turn}",
            )
            turn += 1
            last_text = str(scrub_secrets(resp.text))

            # Enforce post-turn token/cost budget right away
            if tokens_in + tokens_out > budget.max_tokens:
                final_stop = StopReason.BUDGET_TOKENS
                self._record_failure(failure_classes, "budget_exhaustion")
                break
            if budget.estimate_cost(tokens_in, tokens_out) > budget.max_cost_usd:
                final_stop = StopReason.BUDGET_COST
                self._record_failure(failure_classes, "budget_exhaustion")
                break

            if resp.stop_reason == StopReason.REFUSAL:
                # Never auto-retry refusal with rephrasing; escalate to human immediately
                final_stop = StopReason.REFUSAL
                last_text = f"Model refused; escalated to human. Detail: {resp.text}"
                break

            if resp.stop_reason == StopReason.MAX_TOKENS:
                # Never treat truncated output or partial JSON as complete
                final_stop = StopReason.MAX_TOKENS
                self._record_failure(failure_classes, "budget_exhaustion")
                last_text = f"Truncated output (max_tokens); not treated as success. Partial={resp.partial}"
                break

            if resp.stop_reason == StopReason.STOP_SEQUENCE:
                final_stop = StopReason.STOP_SEQUENCE
                break

            if resp.stop_reason == StopReason.PAUSE_TURN:
                messages.append({"role": "assistant", "content": resp.text or "[pause_turn]"})
                messages.append({"role": "user", "content": "Continue from paused turn."})
                continue

            if resp.stop_reason == StopReason.END_TURN:
                gate = self.hooks.on_stop(resp.text, evidence)
                if gate.decision == "allow":
                    final_stop = StopReason.END_TURN
                    completed_gate = True
                    break
                completion_revisions += 1
                self._record_failure(failure_classes, "premature_completion")
                if completion_revisions >= budget.max_completion_revisions:
                    final_stop = StopReason.COMPLETION_GATE_FAILED
                    last_text = f"Completion gate failed after {completion_revisions} attempts: {gate.reason}"
                    break
                messages.append({"role": "assistant", "content": resp.text})
                messages.append({"role": "user", "content": f"[STOP HOOK FEEDBACK] {gate.reason}"})
                continue

            if resp.stop_reason == StopReason.TOOL_USE:
                if not resp.tool_calls:
                    final_stop = StopReason.NO_PROGRESS
                    self._record_failure(failure_classes, "loop_no_progress")
                    break

                assistant_blocks = [
                    {"type": "tool_use", "id": c.id, "name": c.name, "input": c.input}
                    for c in resp.tool_calls
                ]
                messages.append({"role": "assistant", "content": assistant_blocks})

                result_blocks: list[dict[str, Any]] = []
                loop_tripped: StopReason | None = None
                for idx_c, call in enumerate(resp.tool_calls):
                    fp = _call_fingerprint(call.name, call.input)
                    fp_counts[fp] = fp_counts.get(fp, 0) + 1
                    recent_fps.append(fp)
                    if fp_counts[fp] > budget.repeat_limit:
                        loop_tripped = StopReason.NO_PROGRESS
                        self._record_failure(failure_classes, "loop_no_progress")
                    elif _is_oscillating(recent_fps):
                        loop_tripped = StopReason.OSCILLATION
                        self._record_failure(failure_classes, "loop_no_progress")
                    if loop_tripped is not None:
                        # Append error tombstones for skipped calls so tool_use -> tool_result pairing stays intact (REV-012, AG03)
                        for skipped in resp.tool_calls[idx_c:]:
                            result_blocks.append(
                                ToolResult(
                                    tool_use_id=skipped.id,
                                    name=skipped.name,
                                    is_error=True,
                                    content=json.dumps(
                                        {
                                            "error": f"Stopped by loop guard: {loop_tripped.value}",
                                            "code": loop_tripped.value,
                                            "retryable": False,
                                        },
                                        ensure_ascii=False,
                                    ),
                                    retryable=False,
                                    code=loop_tripped.value,
                                ).to_message_block()
                            )
                        break

                    step_id = None
                    if active_plan is not None:
                        step_id = next(
                            (s.step_id for s in active_plan.steps if s.status in {"pending", "in_progress", "failed"}),
                            None,
                        )
                    tr = self._execute_single_tool(
                        call,
                        run_id=rid,
                        parent_span_id=turn_span["span_id"],
                        blocked_actions=blocked_actions,
                        failure_classes=failure_classes,
                        completed_keys=completed_keys,
                        step_id=step_id,
                    )
                    tool_calls_made += 1
                    result_blocks.append(tr.to_message_block())
                    if not tr.is_error:
                        evidence.append(f"{call.name}:{call.id}:ok")
                        if active_plan is not None and step_id is not None:
                            for st in active_plan.steps:
                                if st.step_id == step_id:
                                    st.status = "done"
                                    st.attempts += 1
                                    st.evidence = tr.content[:140]
                                    break
                    else:
                        if active_plan is not None and step_id is not None:
                            for st in active_plan.steps:
                                if st.step_id == step_id:
                                    st.attempts += 1
                                    blocked_codes = {
                                        "permission_deny",
                                        "permission_ask",
                                        "tool_belt_deny",
                                        "plan_mode_readonly",
                                        "destructive_rm_rf",
                                        "sql_drop",
                                        "force_push_main",
                                        "pipe_to_shell",
                                        "chmod_777",
                                        "sudo_exec",
                                    }
                                    st.status = "blocked" if tr.code in blocked_codes else "failed"
                                    if st.status == "failed" and active_plan.replan_count < 2:
                                        active_plan.replan_count += 1
                                        active_plan.decisions.append(
                                            f"Replan #{active_plan.replan_count} after {st.step_id} failed ({tr.code}): retry or fall back to read-only inspection."
                                        )
                                    break

                # AG03: return ALL parallel tool_result blocks together with matching tool_use_id (even on loop trip)
                messages.append({"role": "user", "content": result_blocks})
                if loop_tripped is not None:
                    final_stop = loop_tripped
                    break

                # AG09: checkpoint after every step
                if self.checkpoint_store is not None and active_plan is not None:
                    self.checkpoint_store.save(
                        plan=active_plan,
                        next_turn=turn,
                        status="running",
                        completed_idempotency_keys=completed_keys,
                        counters=_snapshot_counters(),
                    )

        elapsed_ms = (elapsed_carry + (time.monotonic() - start_time)) * 1000.0
        if self.checkpoint_store is not None and active_plan is not None and final_stop != StopReason.PAUSE_TURN:
            self.checkpoint_store.save(
                plan=active_plan,
                next_turn=turn,
                status="completed" if completed_gate else f"stopped:{final_stop.value}",
                completed_idempotency_keys=completed_keys,
                counters={
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                    "tool_calls_made": tool_calls_made,
                    "elapsed_seconds": round(elapsed_ms / 1000.0, 4),
                    "completion_revisions": completion_revisions,
                    "fp_counts": dict(fp_counts),
                    "recent_fps": list(recent_fps),
                    "evidence": list(evidence),
                    "blocked_actions": list(blocked_actions),
                    "failure_classes": list(failure_classes),
                },
            )
        self.tracer.emit(
            kind="stop",
            parent_span_id=session_span["span_id"],
            prompt_version=self.config.prompt_version,
            model_id=self.provider.model_id,
            stop_reason=final_stop.value,
            latency_ms=elapsed_ms,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            is_error=not completed_gate,
            note=f"turns={turn} tool_calls={tool_calls_made} failures={failure_classes}",
        )
        return AgentRunResult(
            run_id=rid,
            trace_id=self.tracer.trace_id,
            stop_reason=final_stop,
            final_text=last_text,
            turns=turn,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=budget.estimate_cost(tokens_in, tokens_out),
            elapsed_ms=round(elapsed_ms, 3),
            tool_calls_made=tool_calls_made,
            blocked_actions=blocked_actions,
            failure_classes=failure_classes,
            completed_gate=completed_gate,
            evidence=evidence,
        )
