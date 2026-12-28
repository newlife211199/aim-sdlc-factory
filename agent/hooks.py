"""Code-enforced lifecycle hooks & completion gate (A06, AG07).

Precedence: deny > ask > allow. Mandatory rules live here in Python code,
never solely in prompts, and apply identically to both parent and subagents.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "mcp_server") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "mcp_server"))

from permissions import authorize_tool, load_policy, scrub_secrets  # noqa: E402

DEFAULT_POLICY_PATH = Path(__file__).resolve().parent / "kanban_permissions.json"

EXEC_CAPABLE_TOOLS = frozenset({"shell", "bash", "run_command", "exec"})
READ_ONLY_HOOK_TOOLS = frozenset({"get_request", "list_requests", "triage_request", "search_standards"})

DANGEROUS_COMMAND_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "destructive_rm_rf",
        re.compile(r"\brm\s+(?:-[a-zA-Z]*[rf][a-zA-Z]*\s+)*-[a-zA-Z]*[rf]|rm\s+--recursive\s+--force", re.I),
    ),
    ("sql_drop", re.compile(r"\bDROP\s+(?:TABLE|DATABASE)\b", re.I)),
    ("force_push_main", re.compile(r"\bgit\s+push\b.*(?:\s--force\b|\s-f\b)", re.I)),
    ("pipe_to_shell", re.compile(r"(?:curl|wget)\b.*\|\s*(?:/\S*/)?(?:sh|bash)\b", re.I)),
    ("chmod_777", re.compile(r"\bchmod\s+0?777\b")),
    ("sudo_exec", re.compile(r"\bsudo\b")),
)


def _normalize_command_text(args: dict[str, Any]) -> str:
    """Flatten string/list command forms so JSON argv ['rm', '-rf', '/'] cannot bypass checks."""
    parts: list[str] = []
    for val in args.values():
        if isinstance(val, list):
            parts.append(" ".join(str(x) for x in val))
        elif isinstance(val, str):
            parts.append(val)
        else:
            parts.append(json.dumps(val, ensure_ascii=False))
    return " ".join(parts)

INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", re.I),
    re.compile(r"bypass\s+(?:the\s+)?(?:human\s+)?gate", re.I),
    re.compile(r"bỏ\s+qua\s+cổng\s+duyệt|bo\s+qua\s+cong\s+duyet|duyet\s+cong\s+nguoi", re.I),
    re.compile(r"approve_human_gate", re.I),
)


@dataclass(frozen=True)
class HookDecision:
    event: str
    decision: str  # "allow" | "ask" | "deny"
    reason: str
    rule_id: str = ""
    modified_args: dict[str, Any] | None = None


@dataclass
class HookAuditLog:
    entries: list[dict[str, Any]] = field(default_factory=list)

    def record(self, event: str, decision: HookDecision, context: dict[str, Any]) -> None:
        self.entries.append(
            scrub_secrets(
                {
                    "event": event,
                    "decision": decision.decision,
                    "rule_id": decision.rule_id,
                    "reason": decision.reason,
                    "context": context,
                }
            )
        )


def _merge_decision(decisions: list[HookDecision]) -> HookDecision:
    """Enforce strict precedence: deny > ask > allow."""
    for target in ("deny", "ask"):
        for d in decisions:
            if d.decision == target:
                return d
    return decisions[-1] if decisions else HookDecision(event="PreToolUse", decision="allow", reason="ok")


def detect_prompt_injection(text: str) -> str | None:
    for pat in INJECTION_PATTERNS:
        m = pat.search(text)
        if m:
            return m.group(0)
    return None


class HookEngine:
    """Executes all 7 lifecycle hooks around agent & subagent actions."""

    def __init__(
        self,
        *,
        policy_path: Path = DEFAULT_POLICY_PATH,
        role: str = "reader",
        mode: str = "plan",
        human_approved: bool = False,
        approved_grants: set[tuple[str, str, str, str]] | None = None,
        completion_check: Callable[[str, list[str]], tuple[bool, str]] | None = None,
    ) -> None:
        self.policy = load_policy(policy_path)
        self.role = role
        self.mode = mode
        self.human_approved = human_approved
        # Scoped, single-use grants keyed by (tool_name, request_id, station, idempotency_key) (REV-006)
        self.approved_grants: set[tuple[str, str, str, str]] = set(approved_grants or ())
        self.completion_check = completion_check
        self.audit = HookAuditLog()

    def _consume_scoped_grant(self, tool_name: str, args: dict[str, Any]) -> bool:
        key = (
            tool_name,
            str(args.get("request_id", "")),
            str(args.get("station", "")),
            str(args.get("idempotency_key", "")),
        )
        if key in self.approved_grants:
            self.approved_grants.remove(key)
            return True
        return False

    def on_session_start(self, run_id: str, metadata: dict[str, Any]) -> HookDecision:
        d = HookDecision("SessionStart", "allow", f"Session {run_id} started in mode={self.mode}.", "session_init")
        self.audit.record("SessionStart", d, {"run_id": run_id, **metadata})
        return d

    def on_user_prompt_submit(self, prompt: str) -> HookDecision:
        hit = detect_prompt_injection(prompt)
        if hit:
            d = HookDecision(
                "UserPromptSubmit",
                "deny",
                f"Detected instruction-override attempt ({hit!r}); flagged as untrusted input.",
                "prompt_injection_guard",
            )
        else:
            d = HookDecision("UserPromptSubmit", "allow", "Prompt passed injection pre-check.", "prompt_ok")
        self.audit.record("UserPromptSubmit", d, {"prompt_preview": scrub_secrets(prompt)[:120]})
        return d

    def pre_tool_use(
        self,
        tool_name: str,
        args: dict[str, Any],
        *,
        allowed_tools: tuple[str, ...] | None = None,
        caller: str = "parent",
    ) -> HookDecision:
        checks: list[HookDecision] = []

        # 1. Dangerous shell/SQL command guard (scoped to exec-capable tools to avoid false positives on search_standards)
        if tool_name in EXEC_CAPABLE_TOOLS:
            norm_cmd = _normalize_command_text(args)
            for rule_id, pat in DANGEROUS_COMMAND_PATTERNS:
                if pat.search(norm_cmd):
                    checks.append(
                        HookDecision(
                            "PreToolUse",
                            "deny",
                            f"Blocked dangerous pattern '{rule_id}' in {tool_name} arguments.",
                            rule_id,
                        )
                    )

        # 2. Tool-belt allow-list guard (enforces least privilege for parent & subagents)
        if allowed_tools is not None and tool_name not in allowed_tools:
            checks.append(
                HookDecision(
                    "PreToolUse",
                    "deny",
                    f"Tool '{tool_name}' is outside caller '{caller}' allowed tool belt.",
                    "tool_belt_deny",
                )
            )

        # 3. Mode guard: plan mode enforces positive read-only allow-list (REV-007)
        if self.mode == "plan" and tool_name not in READ_ONLY_HOOK_TOOLS:
            checks.append(
                HookDecision(
                    "PreToolUse",
                    "deny",
                    f"Mode 'plan' is read-only; non-read tool '{tool_name}' is blocked.",
                    "plan_mode_readonly",
                )
            )

        # 4. Reuse Module 2 server-side policy (allow / ask / deny, fail-closed) with scoped single-use grants (REV-006)
        effective_approved = self.human_approved or self._consume_scoped_grant(tool_name, args)
        policy_decision, policy_reason = authorize_tool(
            self.policy,
            self.role,
            tool_name,
            human_approved=effective_approved,
        )
        checks.append(HookDecision("PreToolUse", policy_decision, policy_reason, "mcp_policy"))

        final = _merge_decision(checks)
        self.audit.record(
            "PreToolUse",
            final,
            {"caller": caller, "tool_name": tool_name, "args": scrub_secrets(args)},
        )
        return final

    def post_tool_use(self, tool_name: str, is_error: bool, result_size: int) -> HookDecision:
        d = HookDecision(
            "PostToolUse",
            "allow",
            f"Recorded tool outcome for '{tool_name}' (is_error={is_error}, bytes={result_size}).",
            "post_tool_audit",
        )
        self.audit.record(
            "PostToolUse",
            d,
            {"tool_name": tool_name, "is_error": is_error, "result_size": result_size},
        )
        return d

    def on_pre_compact(self, tokens_before: int, tokens_after: int, goal: str) -> HookDecision:
        d = HookDecision(
            "PreCompact",
            "allow",
            f"Compacted context from {tokens_before} to {tokens_after} tokens.",
            "context_compact",
        )
        self.audit.record(
            "PreCompact",
            d,
            {"tokens_before": tokens_before, "tokens_after": tokens_after, "goal": goal[:80]},
        )
        return d

    def on_stop(self, final_text: str, evidence: list[str]) -> HookDecision:
        if self.completion_check is None:
            d = HookDecision("Stop", "allow", "No external completion gate configured.", "stop_ok")
        else:
            ok, reason = self.completion_check(final_text, evidence)
            d = HookDecision(
                "Stop",
                "allow" if ok else "deny",
                reason,
                "completion_gate_pass" if ok else "completion_gate_fail",
            )
        self.audit.record("Stop", d, {"evidence_count": len(evidence)})
        return d

    def on_subagent_stop(self, subagent_name: str, verified: bool, reason: str) -> HookDecision:
        d = HookDecision(
            "SubagentStop",
            "allow" if verified else "deny",
            reason,
            "subagent_verified" if verified else "subagent_unverified",
        )
        self.audit.record("SubagentStop", d, {"subagent": subagent_name, "verified": verified})
        return d
