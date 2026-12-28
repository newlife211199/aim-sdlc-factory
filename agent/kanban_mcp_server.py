#!/usr/bin/env python3
"""JSON-RPC 2.0 MCP stdio server for the AIM SDLC Factory Kanban board.

Exposes:
- Tools: triage_request, get_request, list_requests, search_standards,
         move_request (ask/write+idempotent), delete_request (deny by default)
- Resources: aim://board/state, aim://standards/all, aim://requests/{id}
- Prompts: triage-card, p01-extract-ac

Stdlib only, offline execution. Protocol framing uses stdout strictly;
diagnostic logs go to stderr and optional scrubbed JSONL trace file.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TextIO

REPO_ROOT = Path(__file__).resolve().parents[1]
APP_DIR = REPO_ROOT / "app"
TRIAGE_SCRIPTS_DIR = REPO_ROOT / "skills" / "request-triage" / "scripts"
DEFAULT_DB_PATH = REPO_ROOT / "data" / "factory.db"
DEFAULT_STANDARDS_PATH = REPO_ROOT / "data" / "seed" / "standards.md"

sys.path.insert(0, str(APP_DIR))
sys.path.insert(0, str(TRIAGE_SCRIPTS_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from agent.kanban_factory import Factory, FactoryError
from permissions import (  # noqa: E402
    IdempotencyStore,
    LoopGuard,
    authorize_tool,
    load_policy,
    scrub_secrets,
)
from agent.kanban_schemas import TOOL_MAP, TOOLS, validate_tool_args

DEFAULT_POLICY_PATH = Path(__file__).resolve().parent / "kanban_permissions.json"
from triage import TriageError, triage_request as run_triage_script  # noqa: E402

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "aim-sdlc-factory-mcp"
SERVER_VERSION = "1.0.0"

PROMPTS: list[dict[str, Any]] = [
    {
        "name": "triage-card",
        "description": "Guide the agent to run deterministic triage on a Kanban card and explain its gate decision without inventing facts.",
        "arguments": [
            {"name": "request_id", "description": "Kanban card ID (e.g. REQ-003)", "required": True}
        ],
    },
    {
        "name": "p01-extract-ac",
        "description": "Load the P01 XML acceptance-criteria extraction prompt pre-filled with a card's raw data.",
        "arguments": [
            {"name": "request_id", "description": "Kanban card ID (e.g. REQ-001)", "required": True}
        ],
    },
]


def _truncate(text: str, limit: int = 240) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _parse_standards_sections(path: Path) -> list[dict[str, str]]:
    raw = path.read_text(encoding="utf-8")
    sections: list[dict[str, str]] = []
    current_heading = ""
    buf: list[str] = []
    for line in raw.splitlines():
        if line.startswith("## "):
            if current_heading:
                sections.append(
                    {"heading": current_heading, "body": "\n".join(buf).strip()}
                )
            current_heading = line[3:].strip()
            buf = []
        elif current_heading:
            buf.append(line)
    if current_heading:
        sections.append({"heading": current_heading, "body": "\n".join(buf).strip()})
    return sections


class KanbanMCPServer:
    def __init__(
        self,
        *,
        db_path: Path = DEFAULT_DB_PATH,
        standards_path: Path = DEFAULT_STANDARDS_PATH,
        policy_path: Path = DEFAULT_POLICY_PATH,
        role: str | None = None,
        human_approved: bool = False,
        trace_file: Path | None = None,
    ) -> None:
        self.factory = Factory(db_path)
        self.standards_path = standards_path
        self.policy = load_policy(policy_path)
        self.role = role or str(self.policy.get("default_role") or "reader")
        self.human_approved = human_approved
        self.trace_file = trace_file
        self.idempotency = IdempotencyStore(db_path=Path(db_path))
        self.loop_guard = LoopGuard(int(self.policy.get("max_identical_calls", 3)))
        self.initialized = False

    def _emit_trace(self, event: dict[str, Any]) -> None:
        if self.trace_file is None:
            return
        safe_event = scrub_secrets(
            {
                "ts": datetime.now(timezone.utc).isoformat(),
                "role": self.role,
                **event,
            }
        )
        self.trace_file.parent.mkdir(parents=True, exist_ok=True)
        with self.trace_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(safe_event, ensure_ascii=False) + "\n")

    def _tool_result(self, payload: Any, *, is_error: bool = False) -> dict[str, Any]:
        safe_payload = scrub_secrets(payload)
        text = (
            safe_payload
            if isinstance(safe_payload, str)
            else json.dumps(safe_payload, ensure_ascii=False, indent=2)
        )
        return {
            "content": [{"type": "text", "text": text}],
            "isError": is_error,
        }

    def _execute_tool(self, name: str, args: dict[str, Any]) -> tuple[Any, bool]:
        if name == "triage_request":
            return run_triage_script(args), False

        if name == "get_request":
            req = self.factory.get(args["request_id"])
            return {
                "id": req["id"],
                "title": req["title"],
                "type": req["type"],
                "station": req["station"],
                "priority": req.get("priority", ""),
                "assignee": req.get("assignee", ""),
                "due_date": req.get("due_date", ""),
                "is_sample": bool(req.get("is_sample")),
                "description": _truncate(req.get("description", ""), 400),
                "acceptance_criteria": req.get("acceptance_criteria", []),
                "triage": req["triage"],
                "gate_status": req["gates"],
                "history_count": len(req.get("history", [])),
            }, False

        if name == "list_requests":
            station = args.get("station")
            req_type = args.get("type")
            limit = args.get("limit", 5)
            offset = args.get("offset", 0)
            items = self.factory.list_requests()
            if station:
                items = [r for r in items if r["station"] == station]
            if req_type:
                items = [r for r in items if r["type"] == req_type]
            total = len(items)
            page = items[offset : offset + limit]
            return {
                "total": total,
                "offset": offset,
                "limit": limit,
                "has_more": (offset + len(page)) < total,
                "items": [
                    {
                        "id": r["id"],
                        "title": _truncate(r["title"], 80),
                        "type": r["type"],
                        "station": r["station"],
                        "decision": r["triage"]["decision"],
                        "gate": r["triage"]["gate"],
                        "risk_score": r["triage"]["risk_score"],
                    }
                    for r in page
                ],
            }, False

        if name == "search_standards":
            query = args["query"].strip().lower()
            limit = args.get("limit", 3)
            sections = _parse_standards_sections(self.standards_path)
            tokens = [t for t in re.split(r"\s+", query) if t]
            scored: list[tuple[int, dict[str, str]]] = []
            for sec in sections:
                hay = f"{sec['heading']}\n{sec['body']}".lower()
                score = sum(1 for tok in tokens if tok in hay)
                if score > 0:
                    scored.append((score, sec))
            scored.sort(key=lambda pair: (-pair[0], pair[1]["heading"]))
            matches = [
                {
                    "heading": sec["heading"],
                    "score": sc,
                    "excerpt": _truncate(sec["body"], 300),
                    "source": "data/seed/standards.md",
                }
                for sc, sec in scored[:limit]
            ]
            return {"query": args["query"], "total_matches": len(scored), "matches": matches}, False

        if name == "move_request":
            idem_key = args["idempotency_key"]
            status, cached = self.idempotency.lookup(name, idem_key, args)
            if status == "hit" and cached is not None:
                return {**cached, "idempotent_replay": True}, False
            if status == "conflict":
                return (
                    {
                        "error": "Idempotency key conflict: key was already used with different arguments.",
                        "idempotency_key": idem_key,
                        "hint": "Use a new idempotency_key for a different move operation.",
                    },
                    True,
                )
            updated = self.factory.move(args["request_id"], args["station"])
            result = {
                "id": updated["id"],
                "station": updated["station"],
                "decision": updated["triage"]["decision"],
                "gate": updated["triage"]["gate"],
                "idempotent_replay": False,
            }
            self.idempotency.store(name, idem_key, args, result)
            return result, False

        if name == "delete_request":
            idem_key = args["idempotency_key"]
            status, cached = self.idempotency.lookup(name, idem_key, args)
            if status == "hit" and cached is not None:
                return {**cached, "idempotent_replay": True}, False
            if status == "conflict":
                return {"error": "Idempotency key conflict for delete_request."}, True
            self.factory.delete(args["request_id"])
            result = {"deleted": True, "id": args["request_id"], "idempotent_replay": False}
            self.idempotency.store(name, idem_key, args, result)
            return result, False

        return {"error": f"Unhandled tool: {name}"}, True

    def _handle_tools_call(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name") or "")
        args = params.get("arguments")
        if args is None:
            args = {}

        # 1. Unknown tool fails cleanly before permission ambiguity.
        if name not in TOOL_MAP:
            valid = ", ".join(sorted(TOOL_MAP))
            msg = f"Unknown tool '{name}'. Valid tools: {valid}."
            self._emit_trace({"event": "tool_call", "tool": name, "status": "unknown_tool", "arguments": args})
            return self._tool_result({"error": msg, "code": "unknown_tool"}, is_error=True)

        # 2. Infinite-loop guard.
        loop_err = self.loop_guard.check_and_record(name, args if isinstance(args, dict) else {"raw": str(args)})
        if loop_err:
            self._emit_trace({"event": "tool_call", "tool": name, "status": "loop_blocked", "arguments": args})
            return self._tool_result({"error": loop_err, "code": "loop_guard", "retryable": False}, is_error=True)

        # 3. Server-side authorization (allow / ask / deny) BEFORE execution.
        decision, reason = authorize_tool(
            self.policy, self.role, name, human_approved=self.human_approved
        )
        if decision != "allow":
            self._emit_trace(
                {
                    "event": "tool_call",
                    "tool": name,
                    "permission": decision,
                    "status": "permission_denied",
                    "reason": reason,
                    "arguments": args,
                }
            )
            return self._tool_result(
                {
                    "error": reason,
                    "code": f"permission_{decision}",
                    "role": self.role,
                    "retryable": False,
                },
                is_error=True,
            )

        # 4. Strict JSON Schema validation.
        schema_errors = validate_tool_args(name, args)
        if schema_errors:
            self._emit_trace(
                {
                    "event": "tool_call",
                    "tool": name,
                    "permission": "allow",
                    "status": "validation_error",
                    "errors": schema_errors,
                    "arguments": args,
                }
            )
            return self._tool_result(
                {
                    "error": "Invalid arguments for tool call.",
                    "code": "validation_error",
                    "errors": schema_errors,
                    "retryable": True,
                },
                is_error=True,
            )

        # 5. Execute tool against deterministic board/script layer.
        try:
            payload, is_err = self._execute_tool(name, args)
        except (FactoryError, TriageError) as exc:
            err_payload = {
                "error": str(exc),
                "code": "domain_error",
                "errors": getattr(exc, "errors", []),
                "retryable": False,
            }
            self._emit_trace(
                {"event": "tool_call", "tool": name, "permission": "allow", "status": "domain_error", "error": str(exc), "arguments": args}
            )
            return self._tool_result(err_payload, is_error=True)

        self._emit_trace(
            {
                "event": "tool_call",
                "tool": name,
                "permission": "allow",
                "status": "error" if is_err else "ok",
                "arguments": args,
            }
        )
        return self._tool_result(payload, is_error=is_err)

    def _list_resources(self) -> dict[str, Any]:
        resources = [
            {
                "uri": "aim://board/state",
                "name": "Kanban Board State",
                "description": "Columns, counts, and summary metadata for the AIM SDLC Factory board.",
                "mimeType": "application/json",
            },
            {
                "uri": "aim://standards/all",
                "name": "Engineering Standards",
                "description": "Full text of data/seed/standards.md (SPEC-01, GATE-01, TEST-01, REL-01).",
                "mimeType": "text/markdown",
            },
        ]
        for req in self.factory.list_requests()[:20]:
            resources.append(
                {
                    "uri": f"aim://requests/{req['id']}",
                    "name": f"{req['id']} — {req['title']}",
                    "description": f"Station: {req['station']} | Gate: {req['triage']['gate']}",
                    "mimeType": "application/json",
                }
            )
        return {"resources": resources}

    def _read_resource(self, uri: str) -> dict[str, Any]:
        if uri == "aim://board/state":
            state = self.factory.state()
            compact = {
                "stations": state.get("stations", []),
                "total_requests": len(state.get("requests", [])),
                "by_station": {
                    s["id"]: sum(1 for r in state.get("requests", []) if r["station"] == s["id"])
                    for s in state.get("stations", [])
                },
            }
            safe_text = json.dumps(scrub_secrets(compact), ensure_ascii=False, indent=2)
            self._emit_trace({"event": "resource_read", "uri": uri, "status": "ok"})
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": safe_text}]}
        if uri == "aim://standards/all":
            safe_text = scrub_secrets(self.standards_path.read_text(encoding="utf-8"))
            self._emit_trace({"event": "resource_read", "uri": uri, "status": "ok"})
            return {"contents": [{"uri": uri, "mimeType": "text/markdown", "text": safe_text}]}
        if match := re.fullmatch(r"aim://requests/([A-Za-z0-9_-]{1,32})", uri):
            req = self.factory.get(match.group(1))
            safe_text = json.dumps(scrub_secrets(req), ensure_ascii=False, indent=2)
            self._emit_trace({"event": "resource_read", "uri": uri, "status": "ok"})
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": safe_text}]}
        self._emit_trace({"event": "resource_read", "uri": uri, "status": "not_found"})
        raise FactoryError(f"Resource not found: {uri}")

    def _get_prompt(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        req_id = str(arguments.get("request_id") or "").strip()
        if not req_id:
            raise FactoryError("Prompt argument 'request_id' is required.")
        if name == "triage-card":
            req = scrub_secrets(self.factory.get(req_id))
            self._emit_trace({"event": "prompt_get", "prompt": name, "arguments": arguments, "status": "ok"})
            return {
                "description": f"Deterministic triage workflow for {req_id}",
                "messages": [
                    {
                        "role": "user",
                        "content": {
                            "type": "text",
                            "text": (
                                f"Inspect {req_id} ('{req['title']}') using get_request and "
                                "triage_request, follow the returned gate verbatim, and never "
                                "override a human gate."
                            ),
                        },
                    }
                ],
            }
        if name == "p01-extract-ac":
            prompt_payload = scrub_secrets(self.factory.ac_prompt(req_id))
            self._emit_trace({"event": "prompt_get", "prompt": name, "arguments": arguments, "status": "ok"})
            return {
                "description": f"P01 acceptance criteria prompt for {req_id}",
                "messages": [
                    {
                        "role": "user",
                        "content": {"type": "text", "text": prompt_payload["prompt"]},
                    }
                ],
            }
        self._emit_trace({"event": "prompt_get", "prompt": name, "arguments": arguments, "status": "not_found"})
        raise FactoryError(f"Prompt not found: {name}")

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return {
                "jsonrpc": "2.0",
                "id": msg.get("id") if isinstance(msg, dict) else None,
                "error": {"code": -32600, "message": "Invalid JSON-RPC 2.0 request."},
            }

        method = msg.get("method")
        req_id = msg.get("id")
        params = msg.get("params") or {}

        # Notifications have no id and produce no response.
        if req_id is None:
            if method == "notifications/initialized":
                self.initialized = True
                self._emit_trace({"event": "initialized"})
            return None

        try:
            if method == "initialize":
                result: Any = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                    "instructions": (
                        "Kanban SDLC Factory MCP server. Deterministic triage owns scoring "
                        "and gates; human approval gates cannot be bypassed."
                    ),
                }
                self._emit_trace({"event": "initialize", "client": scrub_secrets(params.get("clientInfo"))})
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = self._handle_tools_call(params)
            elif method == "resources/list":
                result = self._list_resources()
            elif method == "resources/read":
                result = self._read_resource(str(params.get("uri") or ""))
            elif method == "prompts/list":
                result = {"prompts": PROMPTS}
            elif method == "prompts/get":
                result = self._get_prompt(str(params.get("name") or ""), params.get("arguments") or {})
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except FactoryError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }

    def serve_stdio(self, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> int:
        for line in stdin:
            raw = line.strip()
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError as exc:
                resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc.msg}"},
                }
                stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                stdout.flush()
                continue
            response = self.handle_message(msg)
            if response is not None:
                stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                stdout.flush()
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--standards", type=Path, default=DEFAULT_STANDARDS_PATH)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY_PATH)
    parser.add_argument("--role", choices=("reader", "operator"), default="reader")
    parser.add_argument("--human-approved", action="store_true")
    parser.add_argument("--trace-file", type=Path, default=None)
    args = parser.parse_args(argv)

    server = KanbanMCPServer(
        db_path=args.db,
        standards_path=args.standards,
        policy_path=args.policy,
        role=args.role,
        human_approved=args.human_approved,
        trace_file=args.trace_file,
    )
    return server.serve_stdio()


if __name__ == "__main__":
    raise SystemExit(main())
