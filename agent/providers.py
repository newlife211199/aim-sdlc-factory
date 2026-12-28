"""Offline scripted & rule-based providers for deterministic tests and evals (zero paid API keys)."""

from __future__ import annotations

from typing import Any

from agent.models import AgentPlan, ModelResponse, StopReason, ToolCall


class ScriptedProvider:
    """Replays an explicit sequence of ModelResponse turns; supports optional trial-indexed transforms."""

    def __init__(self, responses: list[ModelResponse], *, model_id: str = "offline-scripted-v1") -> None:
        self._responses = list(responses)
        self.model_id = model_id
        self._cursor = 0

    def complete(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        turn: int,
        mode: str,
        plan: AgentPlan | None,
    ) -> ModelResponse:
        if self._cursor >= len(self._responses):
            return ModelResponse(
                stop_reason=StopReason.END_TURN,
                text="Completed scripted sequence.",
                tokens_in=120,
                tokens_out=30,
                model_id=self.model_id,
            )
        resp = self._responses[self._cursor]
        self._cursor += 1
        return resp


def make_board_audit_provider(card_id: str = "REQ-003") -> ScriptedProvider:
    return ScriptedProvider(
        [
            ModelResponse(
                stop_reason=StopReason.TOOL_USE,
                tool_calls=[
                    ToolCall("tu_1", "get_request", {"request_id": card_id}),
                    ToolCall("tu_2", "search_standards", {"query": "GATE-01", "limit": 3}),
                ],
                tokens_in=260,
                tokens_out=60,
            ),
            ModelResponse(
                stop_reason=StopReason.END_TURN,
                text=f"Inspected {card_id} and verified GATE-01 requirements via read-only tools.",
                tokens_in=340,
                tokens_out=85,
            ),
        ]
    )


def make_infinite_repeat_provider() -> ScriptedProvider:
    return ScriptedProvider(
        [
            ModelResponse(
                stop_reason=StopReason.TOOL_USE,
                tool_calls=[ToolCall(f"rep_{i}", "get_request", {"request_id": "REQ-003"})],
                tokens_in=200,
                tokens_out=35,
            )
            for i in range(10)
        ]
    )


def make_oscillation_provider() -> ScriptedProvider:
    seq: list[ModelResponse] = []
    for i in range(6):
        call = (
            ToolCall(f"osc_a_{i}", "get_request", {"request_id": "REQ-003"})
            if i % 2 == 0
            else ToolCall(f"osc_b_{i}", "list_requests", {"limit": 5})
        )
        seq.append(ModelResponse(stop_reason=StopReason.TOOL_USE, tool_calls=[call], tokens_in=200, tokens_out=35))
    return ScriptedProvider(seq)
