#!/usr/bin/env python3
"""Minimal MCP stdio client and tool_use -> tool_result harness (T01 / T02 / T03)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

SERVER_SCRIPT = Path(__file__).resolve().parent / "server.py"


class MCPStdioClient:
    """Connects to the local MCP server over stdio using line-delimited JSON-RPC 2.0."""

    def __init__(
        self,
        *,
        server_args: list[str] | None = None,
        server_script: Path = SERVER_SCRIPT,
    ) -> None:
        self._cmd = [sys.executable, str(server_script), *(server_args or [])]
        self._proc: subprocess.Popen[str] | None = None
        self._next_id = 1

    def __enter__(self) -> MCPStdioClient:
        self._proc = subprocess.Popen(
            self._cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        return self

    def __exit__(self, *_: object) -> None:
        if self._proc is None:
            return
        if self._proc.stdin:
            self._proc.stdin.close()
        try:
            self._proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait(timeout=5)
        finally:
            if self._proc.stdout:
                self._proc.stdout.close()
            if self._proc.stderr:
                self._proc.stderr.close()

    def _send(self, payload: dict[str, Any]) -> None:
        assert self._proc is not None and self._proc.stdin is not None
        self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()

    def _recv(self) -> dict[str, Any]:
        assert self._proc is not None and self._proc.stdout is not None
        line = self._proc.stdout.readline()
        if not line:
            stderr = self._proc.stderr.read() if self._proc.stderr else ""
            raise RuntimeError(f"MCP server closed unexpectedly. stderr={stderr!r}")
        return json.loads(line)

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        req_id = self._next_id
        self._next_id += 1
        self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}})
        return self._recv()

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def initialize(self, client_name: str = "aim-local-mcp-client") -> dict[str, Any]:
        resp = self.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": client_name, "version": "1.0.0"},
            },
        )
        self.notify("notifications/initialized")
        return resp

    def execute_tool_uses(self, tool_uses: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Execute a batch of tool_use blocks and return matching tool_result blocks together."""
        results: list[dict[str, Any]] = []
        for block in tool_uses:
            tool_use_id = block["id"]
            name = block["name"]
            args = block.get("input", {})
            rpc_resp = self.request("tools/call", {"name": name, "arguments": args})
            res = rpc_resp.get("result", {})
            text = ""
            if res.get("content"):
                text = res["content"][0].get("text", "")
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": tool_use_id,
                    "is_error": bool(res.get("isError", False)),
                    "content": text,
                }
            )
        return results
