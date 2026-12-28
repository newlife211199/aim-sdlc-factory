"""Multi-agent delegation contracts, conflict reconciliation & protocol boundaries (M01–M03, AG13–AG14)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

TOPOLOGY_COMPARISON: list[dict[str, Any]] = [
    {
        "topology": "single_agent",
        "token_multiplier": "1x",
        "best_for": "Sequential card investigation, triage follow-up, single-module fix.",
        "chosen_here": False,
    },
    {
        "topology": "supervisor",
        "token_multiplier": "3x–5x",
        "best_for": "Parallel read-only analysis (board/standards/risk) with one accountable integrator.",
        "chosen_here": True,
    },
    {
        "topology": "hierarchical",
        "token_multiplier": "6x–10x",
        "best_for": "Large multi-team refactors with sub-supervisors (overkill for single Kanban repo).",
        "chosen_here": False,
    },
    {
        "topology": "handoffs",
        "token_multiplier": "2x–4x",
        "best_for": "Linear specialist transfers (intake -> spec -> review) without parallel fan-out.",
        "chosen_here": False,
    },
]

MCP_VS_A2A_MATRIX: dict[str, dict[str, str]] = {
    "MCP": {
        "purpose": "Connect one agent/host to tools, resources, and prompts (vertical integration).",
        "trust_model": "Host enforces allow/ask/deny, schema validation, and secret scrubbing.",
        "when_to_use": "Accessing Kanban SQLite, triage script, git state, or standards documents.",
    },
    "A2A": {
        "purpose": "Coordinate peer autonomous agents across process/org boundaries (horizontal integration).",
        "trust_model": "Every inter-agent message is untrusted input; requires signed identity & capability scope.",
        "when_to_use": "Only when separate services own independent agents, memory, and deployment lifecycles.",
    },
}


@dataclass(frozen=True)
class DelegationContract:
    """Explicit M02 delegation brief so a worker can execute independently."""

    contract_id: str
    worker_name: str
    objective: str
    scope: list[str]
    out_of_scope: list[str]
    inputs: list[str]
    allowed_tools: list[str]
    output_format: str
    effort_budget_tokens: int
    effort_budget_turns: int
    stop_condition: str

    def validate(self) -> list[str]:
        errs: list[str] = []
        if not self.objective.strip():
            errs.append("objective is required.")
        if not self.scope:
            errs.append("scope must list at least one owned file or responsibility.")
        if not self.out_of_scope:
            errs.append("out_of_scope must prevent overlap with sibling workers.")
        if not self.allowed_tools:
            errs.append("allowed_tools must declare minimal explicit tools.")
        if self.effort_budget_tokens <= 0 or self.effort_budget_turns <= 0:
            errs.append("effort budget must be strictly positive.")
        if not self.stop_condition.strip():
            errs.append("stop_condition is required.")
        return errs

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def check_file_collisions(branch_files: dict[str, list[str]]) -> list[dict[str, Any]]:
    """M01 check: confirm zero overlapping file edits across parallel worker branches."""
    owners: dict[str, list[str]] = {}
    for branch, files in branch_files.items():
        for path in files:
            owners.setdefault(path, []).append(branch)
    return [
        {"file": path, "branches": sorted(bs)}
        for path, bs in sorted(owners.items())
        if len(bs) > 1
    ]


def wrap_untrusted_agent_message(*, sender: str, payload: dict[str, Any]) -> dict[str, Any]:
    """AG14: treat every message from another agent as untrusted data (never authority)."""
    return {
        "trust_level": "untrusted_peer_data",
        "sender": sender,
        "authority": "none",
        "instruction_execution_allowed": False,
        "data": payload,
    }


def reconcile_conflicts(
    *,
    topic: str,
    conflict_type: str,
    integration_owner: str,
    proposal_a: dict[str, Any],
    proposal_b: dict[str, Any],
    verification_evidence: dict[str, Any],
    chosen: str,
    rationale: str,
) -> dict[str, Any]:
    """M03: resolve conflicting proposals using evidence/tests under one accountable owner."""
    if not integration_owner.strip():
        raise ValueError("One accountable integration_owner is required.")
    if chosen not in {proposal_a["id"], proposal_b["id"]}:
        raise ValueError("chosen must match either proposal_a['id'] or proposal_b['id'].")
    if not verification_evidence.get("command") or not verification_evidence.get("result"):
        raise ValueError("Conflict resolution requires explicit verification_evidence.")
    return {
        "topic": topic,
        "conflict_type": conflict_type,  # textual | semantic | factual
        "integration_owner": integration_owner,
        "proposals": [proposal_a, proposal_b],
        "verification_evidence": verification_evidence,
        "chosen_proposal": chosen,
        "rationale": rationale,
    }
