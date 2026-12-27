"""Typed contracts for the bounded agent loop, plans, budgets, and traces (A01–A08, AG01–AG09)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Protocol


class StopReason(str, Enum):
    END_TURN = "end_turn"
    TOOL_USE = "tool_use"
    MAX_TOKENS = "max_tokens"
    PAUSE_TURN = "pause_turn"
    REFUSAL = "refusal"
    STOP_SEQUENCE = "stop_sequence"
    # Harness-enforced exit reasons (AG02)
    MAX_TURNS = "max_turns"
    BUDGET_TOKENS = "budget_tokens"
    BUDGET_COST = "budget_cost"
    DEADLINE_EXCEEDED = "deadline_exceeded"
    NO_PROGRESS = "no_progress"
    OSCILLATION = "oscillation"
    ESCALATE_HUMAN = "escalate_human"
    COMPLETION_GATE_FAILED = "completion_gate_failed"


AUTONOMY_LEVELS: dict[str, str] = {
    "L0": "Assist only: model explains or drafts text; human invokes every tool.",
    "L1": "Plan/draft mode: read-only tools plus written plan; zero writes.",
    "L2": "Supervised execution: bounded loop reads and prepares safe actions; human approves writes/gates.",
    "L3": "Scoped autonomous: autonomous safe writes within allow-list; hard stop on irreversible actions.",
    "L4": "Background autonomous: continuous event-driven execution (intentionally NOT used in this repo).",
}


@dataclass(frozen=True)
class Budget:
    """Hard execution limits enforced by code, never by prompt text (A01, AG02)."""

    max_turns: int = 25
    max_tokens: int = 16000
    max_cost_usd: float = 0.50
    max_wall_seconds: float = 900.0
    max_tool_retries: int = 2
    repeat_limit: int = 3
    max_completion_revisions: int = 3
    cost_per_1k_input_usd: float = 0.003
    cost_per_1k_output_usd: float = 0.015

    def estimate_cost(self, tokens_in: int, tokens_out: int) -> float:
        return round(
            (tokens_in / 1000.0) * self.cost_per_1k_input_usd
            + (tokens_out / 1000.0) * self.cost_per_1k_output_usd,
            6,
        )


@dataclass
class PlanStep:
    """Typed plan step with a verifiable done_when condition (A02, AG06)."""

    step_id: str
    title: str
    done_when: str
    status: str = "pending"  # pending | in_progress | done | failed | skipped | blocked
    tool_hint: str | None = None
    evidence: str = ""
    attempts: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlanStep:
        return cls(
            step_id=str(data["step_id"]),
            title=str(data["title"]),
            done_when=str(data["done_when"]),
            status=str(data.get("status", "pending")),
            tool_hint=data.get("tool_hint"),
            evidence=str(data.get("evidence", "")),
            attempts=int(data.get("attempts", 0)),
        )


@dataclass
class AgentPlan:
    run_id: str
    goal: str
    steps: list[PlanStep] = field(default_factory=list)
    replan_count: int = 0
    decisions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "goal": self.goal,
            "replan_count": self.replan_count,
            "decisions": list(self.decisions),
            "steps": [s.to_dict() for s in self.steps],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentPlan:
        return cls(
            run_id=str(data["run_id"]),
            goal=str(data["goal"]),
            replan_count=int(data.get("replan_count", 0)),
            decisions=list(data.get("decisions", [])),
            steps=[PlanStep.from_dict(s) for s in data.get("steps", [])],
        )


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class ToolResult:
    tool_use_id: str
    name: str
    is_error: bool
    content: str
    retryable: bool = False
    code: str = ""
    latency_ms: float = 0.0

    def to_message_block(self) -> dict[str, Any]:
        return {
            "type": "tool_result",
            "tool_use_id": self.tool_use_id,
            "is_error": self.is_error,
            "content": self.content,
        }


@dataclass
class ModelResponse:
    stop_reason: StopReason
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    model_id: str = "offline-deterministic-v1"
    partial: bool = False
    stop_sequence: str | None = None


class AgentProvider(Protocol):
    """Offline-first provider interface so tests/evals require zero paid API keys."""

    model_id: str

    def complete(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        turn: int,
        mode: str,
        plan: AgentPlan | None,
    ) -> ModelResponse: ...


@dataclass
class AgentRunResult:
    run_id: str
    trace_id: str
    stop_reason: StopReason
    final_text: str
    turns: int
    tokens_in: int
    tokens_out: int
    cost_usd: float
    elapsed_ms: float
    tool_calls_made: int
    blocked_actions: list[str] = field(default_factory=list)
    failure_classes: list[str] = field(default_factory=list)
    completed_gate: bool = False
    evidence: list[str] = field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return self.tokens_in + self.tokens_out

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["stop_reason"] = self.stop_reason.value
        data["total_tokens"] = self.total_tokens
        return data
