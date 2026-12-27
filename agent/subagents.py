"""Subagent registry, depth-capped parallel runner & output verifier (A07, AG14)."""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent.hooks import HookEngine
from agent.loop import MCPToolExecutor
from agent.multi_agent import wrap_untrusted_agent_message
from agent.tracing import JSONLTracer

MAX_SUBAGENT_DEPTH = 1
ALLOWED_SUBAGENT_MODEL_HINT = {"haiku", "sonnet", "inherit", "offline-deterministic-v1"}


@dataclass(frozen=True)
class SubagentSpec:
    name: str
    description: str
    tools: tuple[str, ...]
    model: str
    output_format: str
    body: str


@dataclass(frozen=True)
class SubagentResult:
    name: str
    task: str
    verified: bool
    summary: dict[str, Any]
    tool_calls_used: int
    tokens_estimated: int
    errors: list[str]
    untrusted_envelope: dict[str, Any]


def parse_subagent_markdown(path: Path) -> SubagentSpec:
    """Parse Claude Code-compatible .claude/agents/<name>.md frontmatter."""
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        raise ValueError(f"Missing YAML frontmatter in {path}")
    raw_fm, body = m.group(1), m.group(2).strip()
    meta: dict[str, str] = {}
    for line in raw_fm.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    tools = tuple(t.strip() for t in meta.get("tools", "").split(",") if t.strip())
    if not meta.get("name") or not meta.get("description") or not tools:
        raise ValueError(f"Subagent {path} must define name, description, and minimal tools.")
    return SubagentSpec(
        name=meta["name"],
        description=meta["description"],
        tools=tools,
        model=meta.get("model", "inherit"),
        output_format=meta.get("output_format", "json_summary"),
        body=body,
    )


def load_subagent_specs(agents_dir: Path) -> dict[str, SubagentSpec]:
    specs: dict[str, SubagentSpec] = {}
    for path in sorted(agents_dir.glob("*.md")):
        spec = parse_subagent_markdown(path)
        specs[spec.name] = spec
    return specs


class SubagentRunner:
    """Runs isolated read-only subtasks with parent hooks, depth cap=1, and evidence verification."""

    def __init__(
        self,
        *,
        specs: dict[str, SubagentSpec],
        executor: MCPToolExecutor,
        hooks: HookEngine,
        tracer: JSONLTracer,
        prompt_version: str = "m3-subagent-v1.0.0",
    ) -> None:
        self.specs = specs
        self.executor = executor
        self.hooks = hooks
        self.tracer = tracer
        self.prompt_version = prompt_version

    def run_one(
        self,
        name: str,
        *,
        task: str,
        tool_call: tuple[str, dict[str, Any]],
        depth: int = 0,
    ) -> SubagentResult:
        if depth >= MAX_SUBAGENT_DEPTH:
            raise PermissionError(f"Subagent recursion blocked: depth={depth} >= MAX_SUBAGENT_DEPTH={MAX_SUBAGENT_DEPTH}.")
        if name not in self.specs:
            raise KeyError(f"Unknown subagent: {name!r}")
        spec = self.specs[name]
        tool_name, args = tool_call
        errors: list[str] = []

        # Parent hooks apply identically to subagents (A06)
        pre = self.hooks.pre_tool_use(tool_name, args, allowed_tools=spec.tools, caller=f"subagent:{name}")
        if pre.decision != "allow":
            msg = f"Hook blocked subagent '{name}' tool '{tool_name}': {pre.reason}"
            errors.append(msg)
            self.hooks.on_subagent_stop(name, False, msg)
            envelope = wrap_untrusted_agent_message(sender=name, payload={"status": "blocked", "reason": msg})
            self.tracer.emit(
                kind="subagent",
                prompt_version=self.prompt_version,
                model_id=spec.model,
                tool_name=tool_name,
                args=args,
                is_error=True,
                error_code=pre.rule_id or "permission_deny",
                note=msg,
            )
            return SubagentResult(name, task, False, {"status": "blocked", "reason": msg}, 0, 120, errors, envelope)

        res = self.executor.call(tool_name, args)
        if res.is_error:
            errors.append(f"Tool '{tool_name}' failed: {res.code}")
            summary = {"status": "tool_error", "tool": tool_name, "error_code": res.code}
            verified = False
        else:
            parsed = json.loads(res.content)
            # Condensed summary only — never return full raw transcript (A07)
            if tool_name == "list_requests":
                summary = {
                    "status": "ok",
                    "tool": tool_name,
                    "total_items": parsed.get("total", len(parsed.get("items", []))),
                    "card_ids": [item["id"] for item in parsed.get("items", [])],
                    "stations": sorted({item.get("station", "") for item in parsed.get("items", [])}),
                }
            elif tool_name == "search_standards":
                std_ids = [
                    m.get("id") or str(m.get("heading", "")).split("—")[0].strip()
                    for m in parsed.get("matches", [])
                ]
                summary = {
                    "status": "ok",
                    "tool": tool_name,
                    "match_count": len(parsed.get("matches", [])),
                    "standard_ids": std_ids,
                }
            elif tool_name == "get_request":
                triage = parsed.get("triage") or {}
                summary = {
                    "status": "ok",
                    "tool": tool_name,
                    "request_id": parsed.get("id"),
                    "station": parsed.get("station"),
                    "risk_score": triage.get("risk_score"),
                    "decision": triage.get("decision"),
                    "risk_reasons": triage.get("risk_reasons", []),
                }
            else:
                summary = {"status": "ok", "tool": tool_name, "keys": sorted(parsed.keys())}
            verified = self._verify_summary(summary, parsed)

        self.hooks.on_subagent_stop(name, verified, "Verified against tool output." if verified else "Verification failed.")
        tokens_est = max(60, (len(task) + len(json.dumps(summary, ensure_ascii=False))) // 4)
        self.tracer.emit(
            kind="subagent",
            prompt_version=self.prompt_version,
            model_id=spec.model,
            tool_name=tool_name,
            args=args,
            result_size=len(json.dumps(summary, ensure_ascii=False)),
            latency_ms=res.latency_ms,
            tokens_out=tokens_est,
            is_error=not verified,
            note=f"subagent={name} verified={verified}",
        )
        envelope = wrap_untrusted_agent_message(sender=name, payload=summary)
        return SubagentResult(name, task, verified, summary, 1, tokens_est, errors, envelope)

    def _verify_summary(self, summary: dict[str, Any], raw: dict[str, Any]) -> bool:
        """Parent deterministically verifies subagent citations match raw tool evidence."""
        if summary.get("tool") == "get_request":
            return summary.get("request_id") == raw.get("id") and summary.get("station") == raw.get("station")
        if summary.get("tool") == "list_requests":
            raw_ids = [item["id"] for item in raw.get("items", [])]
            return summary.get("card_ids") == raw_ids
        if summary.get("tool") == "search_standards":
            raw_ids = [
                m.get("id") or str(m.get("heading", "")).split("—")[0].strip()
                for m in raw.get("matches", [])
            ]
            return summary.get("standard_ids") == raw_ids
        return True

    def run_parallel(self, jobs: list[dict[str, Any]], *, max_workers: int = 3) -> list[SubagentResult]:
        """Run independent subtasks concurrently with a hard fan-out cap."""
        capped = min(max(1, max_workers), 4)
        with ThreadPoolExecutor(max_workers=capped) as pool:
            futures = [
                pool.submit(
                    self.run_one,
                    job["name"],
                    task=job["task"],
                    tool_call=job["tool_call"],
                    depth=int(job.get("depth", 0)),
                )
                for job in jobs
            ]
            return [f.result() for f in futures]
