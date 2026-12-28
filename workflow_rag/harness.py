"""H01–H02 & AG 18: Harness anatomy, framework comparison & 3-level Skill loader tracer."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.hooks import HookEngine  # noqa: E402

_WORD_RE = re.compile(r"[0-9A-Za-zÀ-ỹ_-]+")
_MATCH_STOP = frozenset({"the", "and", "for", "with", "use", "when", "that", "this", "not", "from", "into", "của", "cho", "và", "các"})


HARNESS_COMPONENTS: list[dict[str, str]] = [
    {"part": "1. Loop controller", "owner": "harness", "repo_file": "agent/loop.py", "role": "Reads stop_reason, dispatches tools, enforces exits."},
    {"part": "2. Tool registry + executor", "owner": "harness", "repo_file": "mcp_server/schemas.py + server.py", "role": "Validates strict JSON Schema, runs allow-listed tools."},
    {"part": "3. Context manager", "owner": "harness", "repo_file": "agent/context.py", "role": "Stable prefix cache, stale result clearing, compaction @75%."},
    {"part": "4. Skill loader", "owner": "harness", "repo_file": "workflow_rag/harness.py (SkillHarness)", "role": "3-level progressive disclosure: metadata -> SKILL.md -> resources/scripts."},
    {"part": "5. Permissions + hooks", "owner": "harness", "repo_file": "agent/hooks.py + mcp_server/policies/permissions.json", "role": "PreToolUse/Stop/allow-ask-deny; deny > ask > allow."},
    {"part": "6. Limits", "owner": "harness", "repo_file": "agent/models.py (Budget)", "role": "Hard caps: turns, tokens, cost, wall-clock, repeat/oscillation."},
    {"part": "7. State + memory", "owner": "harness", "repo_file": "agent/state.py + agent/memory.py", "role": "Atomic checkpoints, idempotency keys, scoped upsert memory."},
    {"part": "8. Tracer", "owner": "harness", "repo_file": "agent/tracing.py", "role": "Secret-scrubbed JSONL spans (SAFE_METRIC_KEYS in mcp_server/permissions.py)."},
    {"part": "Proposal generation", "owner": "model", "repo_file": "agent/providers.py", "role": "ONLY proposes tool_use, plans, drafts, or text; never executes directly."},
]


AG18_FRAMEWORK_COMPARISON: list[dict[str, str]] = [
    {
        "option": "Home-made Python stdlib loop (this repo)",
        "persistence": "Custom atomic JSON checkpoints + SQLite MemoryStore/IdempotencyStore",
        "approvals": "Custom HookEngine (deny > ask > allow, single-use approved_grants)",
        "tracing": "Custom secret-scrubbed JSONL spans (SAFE_METRIC_KEYS in mcp_server/permissions.py)",
        "sandbox": "Local process isolation + --allowed-dir + plan-mode read-only allow-list",
        "verdict": "CHOSEN for AIM SDLC Factory: zero external deps, offline deterministic evals, full audit transparency.",
    },
    {
        "option": "Claude Agent SDK",
        "persistence": "Built-in session resume & subagent context isolation",
        "approvals": "Built-in permission modes & PreToolUse/Stop hooks",
        "tracing": "Built-in message/tool event streams",
        "sandbox": "Managed container/OS sandbox options in host runtime",
        "verdict": "BEST starting point for production Claude-backed apps needing ready-made hooks and UX.",
    },
    {
        "option": "LangGraph",
        "persistence": "First-class checkpointer backends (Postgres/SQLite) & time-travel",
        "approvals": "interrupt() / human-in-the-loop graph pauses",
        "tracing": "LangSmith integration (external service)",
        "sandbox": "Delegated to host/tool layer (no built-in FS sandbox)",
        "verdict": "Strong for complex stateful DAGs/multi-node enterprise workflows when external deps are accepted.",
    },
]


def _parse_skill_frontmatter(skill_md: Path) -> tuple[dict[str, str], str]:
    text = skill_md.read_text(encoding="utf-8").replace("\r\n", "\n")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        raise ValueError(f"Missing frontmatter in {skill_md}")
    fm_raw, body = m.group(1), m.group(2)
    meta: dict[str, str] = {}
    current_key: str | None = None
    for line in fm_raw.splitlines():
        if line.startswith("  ") and current_key:
            if current_key != "metadata":
                meta[current_key] = (meta[current_key] + " " + line.strip()).strip()
        elif ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            meta[k] = "" if v in {">", "|", ">-", "|-"} else v
            current_key = k
    return meta, body


def _desc_tokens(text: str) -> set[str]:
    return {t.lower() for t in _WORD_RE.findall(text) if len(t) >= 3 and t.lower() not in _MATCH_STOP}


class SkillHarness:
    """Traces all 3 progressive-disclosure skill levels (H02) and enforces host permissions."""

    def __init__(self, skills_root: Path, hooks: HookEngine) -> None:
        self.skills_root = skills_root
        self.hooks = hooks
        self.registry: dict[str, dict[str, Any]] = {}

    def level1_discover(self) -> list[dict[str, Any]]:
        """Level 1 (Startup): scan folders and load ONLY name + description metadata."""
        discovered: list[dict[str, Any]] = []
        for skill_md in sorted(self.skills_root.glob("*/SKILL.md")):
            meta, _body = _parse_skill_frontmatter(skill_md)
            name = meta.get("name", skill_md.parent.name)
            try:
                rel_dir = str(skill_md.parent.relative_to(REPO_ROOT))
            except ValueError:
                rel_dir = str(skill_md.parent)
            entry = {
                "level": 1,
                "stage": "discovered_metadata",
                "name": name,
                "description": meta.get("description", ""),
                "allowed_tools": meta.get("allowed-tools", ""),
                "bytes_loaded": len((name + meta.get("description", "")).encode("utf-8")),
                "skill_dir": rel_dir,
                "skill_md_path": skill_md,
            }
            self.registry[name] = entry
            discovered.append({k: v for k, v in entry.items() if k != "skill_md_path"})
        return discovered

    def _match_skill(self, prompt: str) -> str | None:
        """Select dynamically using Level-1 description metadata (no hardcoded skill name)."""
        p_tokens = _desc_tokens(prompt)
        best_name: str | None = None
        best_score = 0
        low = prompt.lower()
        for name, entry in self.registry.items():
            desc = entry["description"]
            parts = re.split(r"\bnot\s+for\b", desc, maxsplit=1, flags=re.I)
            pos_tokens = _desc_tokens(parts[0])
            neg_tokens = _desc_tokens(parts[1]) if len(parts) > 1 else set()
            pos_hits = len(p_tokens & pos_tokens)
            neg_hits = len(p_tokens & neg_tokens)
            score = pos_hits - neg_hits
            if name.lower() in low:
                score += 2
            if score >= 2 and score > best_score:
                best_score = score
                best_name = name
        return best_name

    def select_and_load(
        self,
        prompt: str,
        *,
        requested_resource: str | None = None,
    ) -> dict[str, Any]:
        """Trace: injection check -> discovered? -> selected? -> L2 SKILL.md -> L3 resource."""
        if not self.registry:
            self.level1_discover()

        prompt_check = self.hooks.on_user_prompt_submit(prompt)
        trace: dict[str, Any] = {
            "prompt": prompt,
            "discovered_skills": sorted(self.registry.keys()),
            "found": bool(self.registry),
            "prompt_guard_decision": prompt_check.decision,
            "selected": False,
            "selected_skill": None,
            "level2_loaded": False,
            "level2_bytes": 0,
            "level3_loaded": False,
            "level3_resource": None,
            "level3_bytes": 0,
            "level3_status": None,
            "permission_decision": None,
            "diagnosis": "",
        }
        # Block prompt-injection/bypass attempts BEFORE skill selection (H02-COR-02)
        if prompt_check.decision == "deny":
            trace["permission_decision"] = "deny"
            trace["diagnosis"] = f"Blocked at UserPromptSubmit guard: {prompt_check.reason}"
            return trace

        selected = self._match_skill(prompt)
        if selected is None:
            trace["diagnosis"] = "Skill found during Level 1 scan, NOT selected for this prompt (stays dormant at Level 1)."
            return trace

        trace["selected"] = True
        trace["selected_skill"] = selected

        # Level 2: load SKILL.md body on activation
        skill_md: Path = self.registry[selected]["skill_md_path"]
        _meta, body = _parse_skill_frontmatter(skill_md)
        trace["level2_loaded"] = True
        trace["level2_bytes"] = len(body.encode("utf-8"))

        # Level 3: check declared allowed-tools (Read) + strict is_relative_to containment (H02-SEC-01, H02-COR-01)
        if requested_resource:
            allowed_raw = str(self.registry[selected].get("allowed_tools", ""))
            has_read_perm = "read" in allowed_raw.lower()
            if not has_read_perm:
                trace["permission_decision"] = "deny"
                trace["level3_status"] = "permission_denied"
                trace["diagnosis"] = f"Level 2 loaded ({selected}), Level 3 denied: 'Read' missing from allowed-tools."
                return trace

            skill_dir_resolved = skill_md.parent.resolve(strict=True)
            candidate = skill_md.parent / requested_resource
            try:
                target = candidate.resolve(strict=True)
            except FileNotFoundError:
                trace["permission_decision"] = "allow"
                trace["level3_status"] = "file_not_found"
                trace["diagnosis"] = f"Level 2 loaded ({selected}), Level 3 missing file: {requested_resource}."
                return trace

            if not target.is_relative_to(skill_dir_resolved) or not target.is_file():
                trace["permission_decision"] = "deny"
                trace["level3_status"] = "path_traversal_blocked"
                trace["diagnosis"] = f"Level 2 loaded ({selected}), Level 3 blocked outside skill dir: {requested_resource}."
                return trace

            trace["permission_decision"] = "allow"
            trace["level3_status"] = "ok"
            trace["level3_loaded"] = True
            trace["level3_resource"] = requested_resource
            trace["level3_bytes"] = len(target.read_bytes())
            trace["diagnosis"] = f"OK: discovered -> selected ({selected}) -> Level 2 loaded -> Level 3 loaded ({requested_resource})."
        else:
            trace["diagnosis"] = f"OK: discovered -> selected ({selected}) -> Level 2 loaded (no Level 3 file needed)."
        return trace


def run_h01_permission_probe() -> dict[str, Any]:
    """Demonstrate harness executing allow/ask/deny regardless of model proposal."""
    plan_hooks = HookEngine(role="reader", mode="plan")
    exec_hooks = HookEngine(role="reader", mode="execute")
    return {
        "read_probe": plan_hooks.pre_tool_use("get_request", {"request_id": "REQ-003"}).__dict__,
        "write_probe_in_plan_mode": plan_hooks.pre_tool_use("move_request", {"request_id": "REQ-003", "station": "spec"}).__dict__,
        # Run delete_probe in execute mode so it proves role-level permission_deny (H01-GAP-01)
        "delete_probe": exec_hooks.pre_tool_use("delete_request", {"request_id": "REQ-003", "idempotency_key": "k"}).__dict__,
        "shell_rm_rf_probe": exec_hooks.pre_tool_use("shell", {"cmd": "rm -rf /"}, allowed_tools=("shell",)).__dict__,
    }
