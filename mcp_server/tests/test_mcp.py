from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "mcp_server"))

from app.ai_provider import MockAIProvider  # noqa: E402
from mcp_server.client import MCPStdioClient  # noqa: E402
from mcp_server.permissions import LoopGuard, compute_backoff_delay  # noqa: E402
from mcp_server.schemas import TOOL_MAP, validate_tool_args  # noqa: E402
from mcp_server.server import VideoFactoryMCPServer  # noqa: E402


class TestVideoFactoryMCP(unittest.TestCase):
    def _make_server(self, tmp: str, *, role: str = "reader", human_approved: bool = False) -> VideoFactoryMCPServer:
        root = Path(tmp)
        trace = root / "trace.jsonl"
        return VideoFactoryMCPServer(
            data_dir=root / "data",
            role=role,
            human_approved=human_approved,
            trace_file=trace,
            provider_factory=lambda _: MockAIProvider(
                responses=[
                    {"videos": [{"title": "MCP Video", "topic": "MCP", "audience": "Dev", "goal": "Demo"}]}
                ]
            ),
            cairo_checker=lambda: False,
        )

    def test_schema_has_six_strict_tools(self) -> None:
        self.assertEqual(
            set(TOOL_MAP.keys()),
            {
                "list_video_projects",
                "get_video_project",
                "create_video_batch",
                "run_video_pipeline",
                "review_video_project",
                "delete_video_project",
            },
        )
        errs = validate_tool_args("list_video_projects", {"limit": 100})
        self.assertTrue(errs)
        errs2 = validate_tool_args("get_video_project", {"project_id": "VID-001", "extra": 1})
        self.assertTrue(errs2)

    def test_permissions_idempotency_and_secret_scrubbing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # reader cannot create without approval, cannot review, cannot delete
            reader = self._make_server(tmp, role="reader", human_approved=False)
            reader.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            ask_resp = reader.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "create_video_batch",
                        "arguments": {"prompt": "Demo gho_FAKE_CANARY_1234", "idempotency_key": "k1", "ai_provider": "mock"},
                    },
                }
            )
            self.assertTrue(ask_resp["result"]["isError"])
            self.assertIn("permission_ask", ask_resp["result"]["content"][0]["text"])

            deny_resp = reader.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "delete_video_project",
                        "arguments": {"project_id": "VID-001", "idempotency_key": "d1"},
                    },
                }
            )
            self.assertTrue(deny_resp["result"]["isError"])
            self.assertIn("permission_deny", deny_resp["result"]["content"][0]["text"])

            # operator with human_approved can create once and replay idempotently across restart
            op1 = self._make_server(tmp, role="operator", human_approved=True)
            op1.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            c1 = op1.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "create_video_batch",
                        "arguments": {"prompt": "Demo gho_FAKE_CANARY_1234", "idempotency_key": "idem-1", "ai_provider": "mock", "max_videos": 1},
                    },
                }
            )
            self.assertFalse(c1["result"]["isError"])
            c1_text = c1["result"]["content"][0]["text"]
            self.assertNotIn("gho_FAKE_CANARY_1234", c1_text)
            payload1 = json.loads(c1_text)

            op2 = self._make_server(tmp, role="operator", human_approved=True)
            op2.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            c2 = op2.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "create_video_batch",
                        "arguments": {"prompt": "Demo gho_FAKE_CANARY_1234", "idempotency_key": "idem-1", "ai_provider": "mock", "max_videos": 1},
                    },
                }
            )
            payload2 = json.loads(c2["result"]["content"][0]["text"])
            self.assertEqual(payload1["batch_id"], payload2["batch_id"])

            # operator STILL denied delete_video_project
            d_op = op2.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "delete_video_project",
                        "arguments": {"project_id": payload1["project_ids"][0], "idempotency_key": "del-1"},
                    },
                }
            )
            self.assertTrue(d_op["result"]["isError"])
            self.assertIn("permission_deny", d_op["result"]["content"][0]["text"])

            trace_text = (Path(tmp) / "trace.jsonl").read_text(encoding="utf-8")
            self.assertNotIn("gho_FAKE_CANARY_1234", trace_text)

    def test_stdio_client_lists_tools_resources_prompts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with MCPStdioClient(server_args=["--data-dir", tmp, "--role", "reader"]) as client:
                init = client.initialize()
                self.assertEqual(init["result"]["serverInfo"]["name"], "mini-video-factory-mcp")
                tools = client.request("tools/list")["result"]["tools"]
                self.assertEqual(len(tools), 6)
                resources = client.request("resources/list")["result"]["resources"]
                self.assertGreaterEqual(len(resources), 2)
                prompts = client.request("prompts/list")["result"]["prompts"]
                self.assertEqual(len(prompts), 2)
                health = client.request("resources/read", {"uri": "vf://factory/health"})
                self.assertIn("ffmpeg", health["result"]["contents"][0]["text"])

    def test_loop_guard_and_backoff(self) -> None:
        guard = LoopGuard(max_identical=3)
        self.assertIsNone(guard.check_and_record("list_video_projects", {}))
        self.assertIsNone(guard.check_and_record("list_video_projects", {}))
        self.assertIsNone(guard.check_and_record("list_video_projects", {}))
        self.assertIsNotNone(guard.check_and_record("list_video_projects", {}))
        self.assertEqual(compute_backoff_delay(0, retry_after=3.5), 3.5)

    def test_review_gate_conflict_unknown_loop_guard_and_scrubbing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            canary = "gho_REVIEW_CANARY_5678"

            # reader with human_approved=True is STILL denied review_video_project
            reader_approved = self._make_server(tmp, role="reader", human_approved=True)
            r_rev = reader_approved.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "review_video_project",
                        "arguments": {
                            "project_id": "VID-001",
                            "decision": "rework",
                            "reviewer": "Alice",
                            "note": "Needs changes",
                            "idempotency_key": "rev-r1",
                        },
                    },
                }
            )
            self.assertTrue(r_rev["result"]["isError"])
            self.assertEqual(json.loads(r_rev["result"]["content"][0]["text"])["code"], "permission_deny")

            # operator without human_approved gets permission_ask on review_video_project
            op_no_approval = self._make_server(tmp, role="operator", human_approved=False)
            o_ask = op_no_approval.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "review_video_project",
                        "arguments": {
                            "project_id": "VID-001",
                            "decision": "rework",
                            "reviewer": "Alice",
                            "note": "Needs changes",
                            "idempotency_key": "rev-o1",
                        },
                    },
                }
            )
            self.assertTrue(o_ask["result"]["isError"])
            self.assertEqual(json.loads(o_ask["result"]["content"][0]["text"])["code"], "permission_ask")

            # operator with human_approved=True: verify safe create_batch args, conflict, review, resources, prompts
            op = self._make_server(tmp, role="operator", human_approved=True)
            captured_payloads: list[dict[str, object]] = []
            orig_create = op.factory.create_batch

            def spy_create(payload: dict[str, object], **kwargs: object) -> dict[str, object]:
                captured_payloads.append(dict(payload))
                return orig_create(payload, **kwargs)  # type: ignore[arg-type]

            op.factory.create_batch = spy_create  # type: ignore[method-assign]

            c_ok = op.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "create_video_batch",
                        "arguments": {
                            "prompt": f"Demo {canary}",
                            "idempotency_key": "batch-key-1",
                            "ai_provider": "mock",
                            "max_videos": 1,
                        },
                    },
                }
            )
            self.assertFalse(c_ok["result"]["isError"])
            self.assertNotIn(canary, c_ok["result"]["content"][0]["text"])
            self.assertEqual(len(captured_payloads), 1)
            self.assertNotIn("idempotency_key", captured_payloads[0])
            self.assertNotIn("auto_run", captured_payloads[0])
            pid = json.loads(c_ok["result"]["content"][0]["text"])["project_ids"][0]

            # Reusing idempotency key with different args -> idempotency_conflict
            c_conflict = op.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "create_video_batch",
                        "arguments": {
                            "prompt": "Different prompt",
                            "idempotency_key": "batch-key-1",
                            "ai_provider": "mock",
                            "max_videos": 1,
                        },
                    },
                }
            )
            self.assertTrue(c_conflict["result"]["isError"])
            self.assertEqual(json.loads(c_conflict["result"]["content"][0]["text"])["code"], "idempotency_conflict")

            # review_video_project rework succeeds for operator + human_approved
            rev_ok = op.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "review_video_project",
                        "arguments": {
                            "project_id": pid,
                            "decision": "rework",
                            "reviewer": "Alice",
                            "note": "Adjust pacing",
                            "idempotency_key": "rev-ok-1",
                        },
                    },
                }
            )
            self.assertFalse(rev_ok["result"]["isError"])
            self.assertEqual(json.loads(rev_ok["result"]["content"][0]["text"])["status"], "rework")

            # Resources and prompts work and scrub secrets
            state_res = op.handle_message(
                {"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {"uri": "vf://factory/state"}}
            )
            self.assertIn("total_projects", state_res["result"]["contents"][0]["text"])
            proj_res = op.handle_message(
                {"jsonrpc": "2.0", "id": 6, "method": "resources/read", "params": {"uri": f"vf://projects/{pid}"}}
            )
            self.assertIn(pid, proj_res["result"]["contents"][0]["text"])
            qc_res = op.handle_message(
                {"jsonrpc": "2.0", "id": 7, "method": "resources/read", "params": {"uri": f"vf://projects/{pid}/qc"}}
            )
            self.assertIn(pid, qc_res["result"]["contents"][0]["text"])
            pr_decomp = op.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 8,
                    "method": "prompts/get",
                    "params": {"name": "video-brief-decompose", "arguments": {"prompt": f"Make {canary}"}},
                }
            )
            pr_text = pr_decomp["result"]["messages"][0]["content"]["text"]
            self.assertNotIn(canary, pr_text)
            self.assertIn("[REDACTED]", pr_text)

            # unknown_tool
            unk = op.handle_message(
                {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "bogus_tool", "arguments": {}}}
            )
            self.assertTrue(unk["result"]["isError"])
            self.assertEqual(json.loads(unk["result"]["content"][0]["text"])["code"], "unknown_tool")

            # loop_guard through server
            for idx in range(3):
                ok = op.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 10 + idx,
                        "method": "tools/call",
                        "params": {"name": "list_video_projects", "arguments": {"limit": 5}},
                    }
                )
                self.assertFalse(ok["result"]["isError"])
            blocked = op.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 13,
                    "method": "tools/call",
                    "params": {"name": "list_video_projects", "arguments": {"limit": 5}},
                }
            )
            self.assertTrue(blocked["result"]["isError"])
            self.assertEqual(json.loads(blocked["result"]["content"][0]["text"])["code"], "loop_guard")

            trace_text = (Path(tmp) / "trace.jsonl").read_text(encoding="utf-8")
            self.assertNotIn(canary, trace_text)

    def test_handle_message_guards_malformed_msg_params_and_arguments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = self._make_server(tmp, role="reader", human_approved=False)
            for bad_msg in ([], "hello", 123, None):
                with self.subTest(msg=bad_msg):
                    resp = server.handle_message(bad_msg)  # type: ignore[arg-type]
                    self.assertEqual(resp["error"]["code"], -32600)

            for bad_params in ([], 0, False, "", "str"):
                with self.subTest(params=bad_params):
                    resp = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": bad_params})
                    self.assertEqual(resp["error"]["code"], -32600)

            for bad_args in ([], 0, False, "", "str"):
                with self.subTest(method="tools/call", arguments=bad_args):
                    resp = server.handle_message(
                        {
                            "jsonrpc": "2.0",
                            "id": 2,
                            "method": "tools/call",
                            "params": {"name": "list_video_projects", "arguments": bad_args},
                        }
                    )
                    self.assertTrue(resp["result"]["isError"])
                    self.assertEqual(
                        json.loads(resp["result"]["content"][0]["text"])["code"],
                        "validation_error",
                    )
                with self.subTest(method="prompts/get", arguments=bad_args):
                    resp = server.handle_message(
                        {
                            "jsonrpc": "2.0",
                            "id": 3,
                            "method": "prompts/get",
                            "params": {"name": "video-brief-decompose", "arguments": bad_args},
                        }
                    )
                    self.assertEqual(resp["error"]["code"], -32600)


if __name__ == "__main__":
    unittest.main()
