"""Persistent plan/progress checkpointing & per-step idempotency (A02, AG06, AG09)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent.models import AgentPlan


class CheckpointStore:
    """Writes typed plan, step progress, and completed idempotency keys to disk after every step."""

    def __init__(self, state_dir: Path, run_id: str) -> None:
        self.state_dir = state_dir
        self.run_id = run_id
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.state_dir / f"{run_id}.checkpoint.json"

    def exists(self) -> bool:
        return self.path.exists()

    def make_idempotency_key(self, step_id: str) -> str:
        return f"{self.run_id}:{step_id}"

    def save(
        self,
        *,
        plan: AgentPlan,
        next_turn: int,
        status: str,
        completed_idempotency_keys: dict[str, Any],
        counters: dict[str, Any] | None = None,
        notes: list[str] | None = None,
    ) -> Path:
        payload = {
            "run_id": self.run_id,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "status": status,
            "next_turn": next_turn,
            "plan": plan.to_dict(),
            "completed_idempotency_keys": completed_idempotency_keys,
            "counters": dict(counters or {}),
            "notes": list(notes or []),
        }
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.path)
        return self.path

    def load(self) -> dict[str, Any]:
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return {
            "run_id": data["run_id"],
            "updated_at": data["updated_at"],
            "status": data["status"],
            "next_turn": int(data["next_turn"]),
            "plan": AgentPlan.from_dict(data["plan"]),
            "completed_idempotency_keys": dict(data.get("completed_idempotency_keys", {})),
            "counters": dict(data.get("counters", {})),
            "notes": list(data.get("notes", [])),
        }

    def next_pending_step(self, plan: AgentPlan) -> str | None:
        for step in plan.steps:
            if step.status in {"pending", "in_progress", "failed"}:
                return step.step_id
        return None
