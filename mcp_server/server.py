#!/usr/bin/env python3
"""JSON-RPC 2.0 MCP stdio server for Mini Video Factory."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, TextIO

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.ai_provider import AIProvider  # noqa: E402
from app.video_factory import FactoryError, VideoFactory  # noqa: E402
from permissions import (  # noqa: E402
    DEFAULT_POLICY_PATH,
    IdempotencyStore,
    LoopGuard,
    authorize_tool,
    load_policy,
    scrub_secrets,
)
from schemas import TOOL_MAP, TOOLS, validate_tool_args  # noqa: E402

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "mini-video-factory-mcp"
SERVER_VERSION = "2.0.0"

PROMPTS: list[dict[str, Any]] = [
    {
        "name": "video-brief-decompose",
        "description": "Guide an agent to decompose a user video request into 1..5 focused video sub-projects.",
        "arguments": [{"name": "prompt", "description": "User video topic or series prompt", "required": True}],
    },
    {
        "name": "video-qc-summary",
        "description": "Summarize a video sub-project's real qc.json report and highlight warnings such as silent_sample.",
        "arguments": [{"name": "project_id", "description": "Sub-project ID (e.g. VID-001)", "required": True}],
    },
]

_WRITE_TOOLS = frozenset({"create_video_batch", "run_video_pipeline", "review_video_project"})
_BATCH_ALLOWED_FIELDS = ("prompt", "render_mode", "palette", "voice", "ai_provider", "max_videos")


def _text_result(payload: Any, *, is_error: bool = False) -> dict[str, Any]:
    safe = scrub_secrets(payload)
    text = json.dumps(safe, ensure_ascii=False, indent=2) if not isinstance(safe, str) else safe
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


class VideoFactoryMCPServer:
    def __init__(
        self,
        *,
        data_dir: Path = REPO_ROOT / "data",
        policy_path: Path = DEFAULT_POLICY_PATH,
        role: str | None = None,
        human_approved: bool = False,
        trace_file: Path | None = None,
        provider_factory: Callable[[str], AIProvider] | None = None,
        cairo_checker: Callable[[], bool] | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        db_path = self.data_dir / "video_factory.db"
        self.factory = VideoFactory(
            db_path=db_path,
            projects_dir=self.data_dir / "projects",
            provider_factory=provider_factory,
            cairo_checker=cairo_checker,
        )
        self.policy = load_policy(policy_path)
        self.role = role or str(self.policy.get("default_role") or "reader")
        self.human_approved = human_approved
        self.trace_file = trace_file
        self.idempotency = IdempotencyStore(db_path=db_path)
        self.loop_guard = LoopGuard(int(self.policy.get("max_identical_calls", 3)))
        self.initialized = False

    def _emit_trace(self, event: dict[str, Any]) -> None:
        if self.trace_file is None:
            return
        safe_event = scrub_secrets(
            {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), **event}
        )
        self.trace_file.parent.mkdir(parents=True, exist_ok=True)
        with self.trace_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(safe_event, ensure_ascii=False) + "\n")

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name not in TOOL_MAP:
            return _text_result(
                {"code": "unknown_tool", "message": f"Unknown tool '{name}'. Valid: {sorted(TOOL_MAP.keys())}"},
                is_error=True,
            )
        loop_err = self.loop_guard.check_and_record(name, args)
        if loop_err:
            self._emit_trace({"event": "loop_guard", "tool": name, "args": args})
            return _text_result({"code": "loop_guard", "retryable": False, "message": loop_err}, is_error=True)

        schema_errors = validate_tool_args(name, args)
        if schema_errors:
            self._emit_trace({"event": "validation_error", "tool": name, "errors": schema_errors})
            return _text_result(
                {"code": "validation_error", "retryable": True, "errors": schema_errors},
                is_error=True,
            )

        decision, reason = authorize_tool(
            self.policy, self.role, name, human_approved=self.human_approved
        )
        if decision != "allow":
            code = "permission_ask" if decision == "ask" else "permission_deny"
            self._emit_trace({"event": code, "tool": name, "role": self.role, "args": args})
            return _text_result({"code": code, "retryable": False, "message": reason}, is_error=True)

        idem_key = args.get("idempotency_key") if name in _WRITE_TOOLS else None
        if idem_key:
            status, cached = self.idempotency.lookup(name, str(idem_key), args)
            if status == "conflict":
                return _text_result(
                    {"code": "idempotency_conflict", "retryable": False, "message": "Idempotency key reused with different arguments."},
                    is_error=True,
                )
            if status == "hit" and cached is not None:
                return _text_result(cached, is_error=False)

        try:
            if name == "list_video_projects":
                payload = {
                    "projects": self.factory.list_projects(
                        batch_id=args.get("batch_id"),
                        status=args.get("status"),
                        limit=int(args.get("limit", 20)),
                        offset=int(args.get("offset", 0)),
                    )
                }
            elif name == "get_video_project":
                payload = self.factory.get_project(str(args["project_id"]))
            elif name == "create_video_batch":
                batch_payload = {k: args[k] for k in _BATCH_ALLOWED_FIELDS if k in args}
                payload = self.factory.create_batch(
                    batch_payload,
                    auto_run=bool(args.get("auto_run", False)),
                    actor="mcp",
                )
            elif name == "run_video_pipeline":
                payload = self.factory.enqueue_run(
                    str(args["project_id"]),
                    from_step=str(args.get("from_step") or "script"),
                    actor="mcp",
                )
            elif name == "review_video_project":
                payload = self.factory.review_project(
                    str(args["project_id"]),
                    decision=str(args["decision"]),
                    reviewer=str(args["reviewer"]),
                    note=str(args["note"]),
                    actor="mcp",
                )
            else:
                return _text_result({"code": "permission_deny", "message": "Operation denied."}, is_error=True)
        except FactoryError as exc:
            self._emit_trace({"event": "tool_error", "tool": name, "error": str(exc)})
            return _text_result({"code": "factory_error", "message": str(exc)}, is_error=True)

        if idem_key:
            self.idempotency.store(name, str(idem_key), args, scrub_secrets(payload))
        self._emit_trace({"event": "tool_ok", "tool": name, "role": self.role, "args": args})
        return _text_result(payload, is_error=False)

    def _list_resources(self) -> list[dict[str, Any]]:
        resources: list[dict[str, Any]] = [
            {"uri": "vf://factory/state", "name": "Factory State", "mimeType": "application/json"},
            {"uri": "vf://factory/health", "name": "Doctor Health", "mimeType": "application/json"},
        ]
        for proj in self.factory.list_projects(limit=20, offset=0):
            pid = proj["id"]
            resources.append({"uri": f"vf://projects/{pid}", "name": f"Project {pid}", "mimeType": "application/json"})
            resources.append({"uri": f"vf://projects/{pid}/qc", "name": f"QC {pid}", "mimeType": "application/json"})
        return resources

    def _read_resource(self, uri: str) -> dict[str, Any]:
        if uri == "vf://factory/state":
            data = self.factory.state_summary()
        elif uri == "vf://factory/health":
            data = self.factory.health()
        else:
            m_qc = re.fullmatch(r"vf://projects/([^/]+)/qc", uri)
            m_proj = re.fullmatch(r"vf://projects/([^/]+)", uri)
            if m_qc:
                proj = self.factory.get_project(m_qc.group(1))
                data = proj.get("qc") or {"project_id": proj["id"], "passed": None, "status": proj["status"]}
            elif m_proj:
                data = self.factory.get_project(m_proj.group(1))
            else:
                raise FactoryError(f"Unknown resource URI: {uri}", status_code=404)
        text = json.dumps(scrub_secrets(data), ensure_ascii=False, indent=2)
        return {"contents": [{"uri": uri, "mimeType": "application/json", "text": text}]}

    def _get_prompt(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "video-brief-decompose":
            prompt_text = str(args.get("prompt") or "").strip()
            msg = (
                "Tách yêu cầu video sau thành 1..5 dự án con ngắn dưới 60 giây (9:16), "
                f"không bịa dữ liệu ngoài yêu cầu:\n\n{prompt_text}"
            )
        elif name == "video-qc-summary":
            proj = self.factory.get_project(str(args.get("project_id") or ""))
            msg = json.dumps(scrub_secrets(proj.get("qc") or {"status": proj["status"]}), ensure_ascii=False, indent=2)
        else:
            raise FactoryError(f"Unknown prompt: {name}", status_code=404)
        return {"description": name, "messages": [{"role": "user", "content": {"type": "text", "text": scrub_secrets(msg)}}]}

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(msg, dict):
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request: expected JSON object"},
            }
        method = msg.get("method")
        req_id = msg.get("id")
        raw_params = msg.get("params")
        if raw_params is None:
            params: dict[str, Any] = {}
        elif isinstance(raw_params, dict):
            params = raw_params
        else:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32600, "message": "Invalid params: expected JSON object"},
            }
        if method == "notifications/initialized":
            self.initialized = True
            return None
        try:
            if method == "initialize":
                self.initialized = True
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": PROTOCOL_VERSION,
                        "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                    },
                }
            if method == "tools/list":
                return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
            if method == "tools/call":
                raw_args = params.get("arguments")
                if raw_args is None:
                    tool_args: dict[str, Any] = {}
                elif isinstance(raw_args, dict):
                    tool_args = raw_args
                else:
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": _text_result(
                            {
                                "code": "validation_error",
                                "retryable": True,
                                "errors": ["arguments must be a JSON object"],
                            },
                            is_error=True,
                        ),
                    }
                res = self._call_tool(str(params.get("name") or ""), tool_args)
                return {"jsonrpc": "2.0", "id": req_id, "result": res}
            if method == "resources/list":
                return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": self._list_resources()}}
            if method == "resources/read":
                return {"jsonrpc": "2.0", "id": req_id, "result": self._read_resource(str(params.get("uri") or ""))}
            if method == "prompts/list":
                return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": PROMPTS}}
            if method == "prompts/get":
                raw_args = params.get("arguments")
                if raw_args is None:
                    prompt_args: dict[str, Any] = {}
                elif isinstance(raw_args, dict):
                    prompt_args = raw_args
                else:
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32600, "message": "Invalid arguments: expected JSON object"},
                    }
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": self._get_prompt(str(params.get("name") or ""), prompt_args),
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        except FactoryError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": scrub_secrets(str(exc))},
            }

    def serve_stdio(self, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            else:
                resp = self.handle_message(msg)
            if resp is not None:
                stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mini Video Factory MCP stdio server")
    parser.add_argument("--data-dir", default=str(REPO_ROOT / "data"))
    parser.add_argument("--role", default=None)
    parser.add_argument("--human-approved", action="store_true")
    parser.add_argument("--trace-file", default=None)
    args = parser.parse_args(argv)
    server = VideoFactoryMCPServer(
        data_dir=Path(args.data_dir),
        role=args.role,
        human_approved=bool(args.human_approved),
        trace_file=Path(args.trace_file) if args.trace_file else None,
    )
    server.serve_stdio()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
