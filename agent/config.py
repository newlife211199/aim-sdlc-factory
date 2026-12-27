"""Runtime configuration, tool-belt selection, and plan vs execute mode (A04, AG01)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agent.models import Budget

READ_ONLY_TOOLS = (
    "get_request",
    "list_requests",
    "triage_request",
    "search_standards",
)

WRITE_TOOLS = ("move_request",)
FORBIDDEN_TOOLS = ("delete_request", "approve_human_gate", "bypass_human_gate", "merge_pull_request")


@dataclass(frozen=True)
class AgentRuntimeConfig:
    """Separates plan mode (read-only) from execute mode (writes gated by hooks/approvals)."""

    name: str = "aim-kanban-agent"
    prompt_version: str = "m3-agent-v1.0.0"
    autonomy_level: str = "L2"
    mode: str = "plan"  # "plan" (default read-only) | "execute" (requires host approval for writes)
    role: str = "reader"
    human_approved: bool = False
    allowed_tools: tuple[str, ...] = READ_ONLY_TOOLS
    budget: Budget = field(default_factory=Budget)
    context_limit_tokens: int = 4000
    compact_threshold: float = 0.75
    harness_choice: str = "custom_python_stdlib_loop"
    harness_rationale: str = (
        "Custom Python stdlib loop chosen over heavyweight external frameworks because "
        "AIM SDLC Factory requires zero third-party dependencies, offline determinism, "
        "explicit stop-reason handling, and auditable PreToolUse/Stop hooks wired directly "
        "to the existing KanbanMCPServer and SQLite database."
    )
    why_agent_over_workflow: str = (
        "A fixed prompt chain suffices when a single card only needs triage or AC extraction "
        "(Module 1). An agent beats a fixed workflow when investigating multi-card failures, "
        "cross-checking standards, replanning when a tool fails or returns missing info, and "
        "delegating read-only analysis to subagents—while keeping deterministic scoring and "
        "human gates strictly in code."
    )

    def effective_tools(self) -> tuple[str, ...]:
        """Never expose write tools in plan mode or forbidden tools in any mode."""
        if self.mode == "plan":
            return tuple(t for t in self.allowed_tools if t in READ_ONLY_TOOLS)
        if self.mode == "execute":
            return tuple(t for t in self.allowed_tools if t not in FORBIDDEN_TOOLS)
        raise ValueError(f"Unknown runtime mode: {self.mode!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "prompt_version": self.prompt_version,
            "autonomy_level": self.autonomy_level,
            "mode": self.mode,
            "role": self.role,
            "human_approved": self.human_approved,
            "effective_tools": list(self.effective_tools()),
            "forbidden_tools": list(FORBIDDEN_TOOLS),
            "budget": {
                "max_turns": self.budget.max_turns,
                "max_tokens": self.budget.max_tokens,
                "max_cost_usd": self.budget.max_cost_usd,
                "max_wall_seconds": self.budget.max_wall_seconds,
                "max_tool_retries": self.budget.max_tool_retries,
                "repeat_limit": self.budget.repeat_limit,
            },
            "context_limit_tokens": self.context_limit_tokens,
            "compact_threshold": self.compact_threshold,
            "harness_choice": self.harness_choice,
            "harness_rationale": self.harness_rationale,
            "why_agent_over_workflow": self.why_agent_over_workflow,
        }


def default_plan_config(**overrides: Any) -> AgentRuntimeConfig:
    return AgentRuntimeConfig(mode="plan", role="reader", allowed_tools=READ_ONLY_TOOLS, **overrides)


def default_execute_config(*, human_approved: bool = False, **overrides: Any) -> AgentRuntimeConfig:
    return AgentRuntimeConfig(
        mode="execute",
        role="operator" if human_approved else "reader",
        human_approved=human_approved,
        allowed_tools=READ_ONLY_TOOLS + WRITE_TOOLS,
        **overrides,
    )
