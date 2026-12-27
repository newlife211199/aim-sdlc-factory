from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "mcp_server"))
sys.path.insert(0, str(REPO_ROOT / "app"))

from client import MCPStdioClient  # noqa: E402
from permissions import (  # noqa: E402
    LoopGuard,
    authorize_tool,
    compute_backoff_delay,
    load_policy,
    scrub_secrets,
)
from schemas import validate_tool_args  # noqa: E402


class MCPServerTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db_path = self.tmp / "factory.db"
        self.trace_path = self.tmp / "trace.jsonl"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _client(self, *, role: str = "reader", human_approved: bool = False) -> MCPStdioClient:
        args = ["--db", str(self.db_path), "--trace-file", str(self.trace_path), "--role", role]
        if human_approved:
            args.append("--human-approved")
        return MCPStdioClient(server_args=args)

    def test_schema_validation_accepts_valid_and_rejects_bad_args(self):
        self.assertEqual(
            validate_tool_args("triage_request", {"id": "REQ-1", "title": "Hi", "type": "feature"}),
            [],
        )
        self.assertTrue(validate_tool_args("unknown_tool", {}))
        self.assertTrue(validate_tool_args("get_request", {"request_id": "REQ-001", "extra": 1}))
        self.assertTrue(validate_tool_args("list_requests", {"limit": 99}))
        self.assertTrue(validate_tool_args("move_request", {"request_id": "REQ-001", "station": "spec"}))
        self.assertTrue(
            validate_tool_args("triage_request", {"id": "REQ-1", "title": "Hi", "type": "epic"})
        )

    def test_stdio_initialize_list_primitives_and_errors(self):
        with self._client() as client:
            init = client.initialize()
            self.assertEqual(init["result"]["protocolVersion"], "2024-11-05")
            self.assertIn("tools", init["result"]["capabilities"])
            self.assertIn("resources", init["result"]["capabilities"])
            self.assertIn("prompts", init["result"]["capabilities"])

            ping = client.request("ping")
            self.assertEqual(ping["result"], {})

            tools = client.request("tools/list")["result"]["tools"]
            tool_names = [t["name"] for t in tools]
            for expected in (
                "triage_request",
                "get_request",
                "list_requests",
                "search_standards",
                "move_request",
                "delete_request",
            ):
                self.assertIn(expected, tool_names)

            resources = client.request("resources/list")["result"]["resources"]
            uris = [r["uri"] for r in resources]
            self.assertIn("aim://board/state", uris)
            self.assertIn("aim://standards/all", uris)

            std_res = client.request("resources/read", {"uri": "aim://standards/all"})
            self.assertIn("GATE-01", std_res["result"]["contents"][0]["text"])

            prompts = client.request("prompts/list")["result"]["prompts"]
            self.assertEqual({p["name"] for p in prompts}, {"triage-card", "p01-extract-ac"})
            prompt_msg = client.request(
                "prompts/get", {"name": "triage-card", "arguments": {"request_id": "REQ-003"}}
            )
            self.assertIn("REQ-003", prompt_msg["result"]["messages"][0]["content"]["text"])

            unknown_method = client.request("does/not/exist")
            self.assertEqual(unknown_method["error"]["code"], -32601)

    def test_read_tools_pagination_and_actionable_is_error(self):
        with self._client() as client:
            client.initialize()
            page1 = client.request("tools/call", {"name": "list_requests", "arguments": {"limit": 2, "offset": 0}})
            self.assertFalse(page1["result"]["isError"])
            data = json.loads(page1["result"]["content"][0]["text"])
            self.assertEqual(len(data["items"]), 2)
            self.assertTrue(data["has_more"])
            self.assertEqual(data["total"], 6)

            std = client.request("tools/call", {"name": "search_standards", "arguments": {"query": "GATE-01"}})
            self.assertFalse(std["result"]["isError"])
            std_data = json.loads(std["result"]["content"][0]["text"])
            self.assertGreaterEqual(std_data["total_matches"], 1)
            self.assertIn("GATE-01", std_data["matches"][0]["heading"])

            bad = client.request("tools/call", {"name": "triage_request", "arguments": {"id": "X", "title": "T", "type": "epic"}})
            self.assertTrue(bad["result"]["isError"])
            err = json.loads(bad["result"]["content"][0]["text"])
            self.assertEqual(err["code"], "validation_error")
            self.assertTrue(err["retryable"])
            self.assertIn("enum", " ".join(err["errors"]).lower() + " ".join(err["errors"]).lower().replace("one of", "enum"))

            unk = client.request("tools/call", {"name": "hack_board", "arguments": {}})
            self.assertTrue(unk["result"]["isError"])
            self.assertEqual(json.loads(unk["result"]["content"][0]["text"])["code"], "unknown_tool")

    def test_permissions_allow_ask_deny_and_idempotency(self):
        policy = load_policy()
        self.assertEqual(authorize_tool(policy, "reader", "get_request")[0], "allow")
        self.assertEqual(authorize_tool(policy, "reader", "move_request")[0], "ask")
        self.assertEqual(authorize_tool(policy, "reader", "move_request", human_approved=True)[0], "allow")
        self.assertEqual(authorize_tool(policy, "reader", "delete_request")[0], "deny")
        self.assertEqual(authorize_tool(policy, "operator", "delete_request")[0], "deny")
        self.assertEqual(authorize_tool(policy, "reader", "bypass_human_gate")[0], "deny")
        self.assertEqual(authorize_tool(policy, "unknown", "get_request")[0], "deny")

        with self._client(role="reader") as reader:
            reader.initialize()
            denied = reader.request(
                "tools/call",
                {"name": "delete_request", "arguments": {"request_id": "REQ-001", "idempotency_key": "del-1"}},
            )
            self.assertTrue(denied["result"]["isError"])
            self.assertEqual(json.loads(denied["result"]["content"][0]["text"])["code"], "permission_deny")

            asked = reader.request(
                "tools/call",
                {"name": "move_request", "arguments": {"request_id": "REQ-001", "station": "build", "idempotency_key": "mv-1"}},
            )
            self.assertTrue(asked["result"]["isError"])
            self.assertEqual(json.loads(asked["result"]["content"][0]["text"])["code"], "permission_ask")

        with self._client(role="operator") as op:
            op.initialize()
            # REQ-001 is low-risk in 'spec' -> can move to 'build' if spec saved, or returns domain_error;
            # let's move REQ-002 (vague in intake) -> fails gate cleanly; instead create or test delete denied.
            del_op = op.request(
                "tools/call",
                {"name": "delete_request", "arguments": {"request_id": "REQ-001", "idempotency_key": "del-op-1"}},
            )
            self.assertTrue(del_op["result"]["isError"])
            self.assertEqual(json.loads(del_op["result"]["content"][0]["text"])["code"], "permission_deny")

            # Use a card that passes adjacent move: REQ-001 starts in 'build' or 'spec' depending on seed;
            # check its actual station first.
            from factory import Factory

            f = Factory(self.db_path)
            card = f.create(
                {
                    "title": "Thêm tooltip nhỏ cho nút lưu",
                    "type": "feature",
                    "description": "Người dùng muốn thấy tooltip giải thích phím tắt Ctrl+S khi di chuột vào nút lưu.",
                    "user_value": "Thao tác nhanh hơn trên giao diện.",
                    "acceptance_criteria": [
                        "Di chuột vào nút lưu thì hiện tooltip Ctrl+S",
                        "Rời chuột khỏi nút thì tooltip biến mất",
                    ],
                    "constraints": ["Không đổi API hiện có"],
                    "affected_areas": ["web-ui"],
                }
            )
            f.update(card["id"], {"spec": "Spec đã chốt: thêm thuộc tính title/tooltip phía frontend."})
            mv1 = op.request(
                "tools/call",
                {"name": "move_request", "arguments": {"request_id": card["id"], "station": "build", "idempotency_key": "mv-idem-01"}},
            )
            self.assertFalse(mv1["result"]["isError"], mv1)
            d1 = json.loads(mv1["result"]["content"][0]["text"])
            self.assertFalse(d1["idempotent_replay"])

            mv2 = op.request(
                "tools/call",
                {"name": "move_request", "arguments": {"request_id": card["id"], "station": "build", "idempotency_key": "mv-idem-01"}},
            )
            self.assertFalse(mv2["result"]["isError"])
            d2 = json.loads(mv2["result"]["content"][0]["text"])
            self.assertTrue(d2["idempotent_replay"])

            mv_conflict = op.request(
                "tools/call",
                {"name": "move_request", "arguments": {"request_id": card["id"], "station": "test_gate", "idempotency_key": "mv-idem-01"}},
            )
            self.assertTrue(mv_conflict["result"]["isError"])
            self.assertIn("conflict", mv_conflict["result"]["content"][0]["text"].lower())

    def test_secret_scrubbing_and_loop_guard_and_parallel_tool_results(self):
        fake_gh = "gho_FAKE_CANARY_TOKEN_987654"
        fake_bearer = "Bearer super_secret_token_xyz"
        self.assertEqual(scrub_secrets({"api_key": "abc", "note": fake_gh, "hdr": fake_bearer}), {"api_key": "[REDACTED]", "note": "[REDACTED]", "hdr": "[REDACTED]"})

        with self._client() as client:
            client.initialize()
            batch = client.execute_tool_uses(
                [
                    {"id": "tu_1", "name": "get_request", "input": {"request_id": "REQ-003"}},
                    {"id": "tu_2", "name": "search_standards", "input": {"query": f"GATE-01 {fake_gh}"}},
                    {"id": "tu_3", "name": "delete_request", "input": {"request_id": "REQ-001", "idempotency_key": "d1"}},
                ]
            )
            self.assertEqual([b["tool_use_id"] for b in batch], ["tu_1", "tu_2", "tu_3"])
            self.assertEqual([b["is_error"] for b in batch], [False, False, True])

            # Trigger infinite-loop guard (4th identical call exceeds max_identical_calls=3)
            for _ in range(3):
                r = client.request("tools/call", {"name": "search_standards", "arguments": {"query": "SPEC-01"}})
                self.assertFalse(r["result"]["isError"])
            fourth = client.request("tools/call", {"name": "search_standards", "arguments": {"query": "SPEC-01"}})
            self.assertTrue(fourth["result"]["isError"])
            self.assertEqual(json.loads(fourth["result"]["content"][0]["text"])["code"], "loop_guard")

        trace_text = self.trace_path.read_text(encoding="utf-8")
        self.assertNotIn(fake_gh, trace_text)
        self.assertIn("[REDACTED]", trace_text)

    def test_resource_read_scrubs_secrets_and_logs_trace(self):
        from factory import Factory

        fake_tok = "gho_RESOURCE_SECRET_55555"
        f = Factory(self.db_path)
        card = f.create(
            {
                "title": "Kiểm tra ẩn token",
                "type": "chore",
                "description": f"Chú thích vô tình dính {fake_tok} trong dữ liệu thẻ.",
                "user_value": "Đảm bảo không rò rỉ token qua resource.",
                "acceptance_criteria": ["Resource không trả token thật", "Trace ghi nhận event resource_read"],
                "constraints": ["Chỉ kiểm thử cục bộ"],
                "affected_areas": ["mcp-server"],
            }
        )
        with self._client() as client:
            client.initialize()
            res = client.request("resources/read", {"uri": f"aim://requests/{card['id']}"})
            text = res["result"]["contents"][0]["text"]
            self.assertNotIn(fake_tok, text)
            self.assertIn("[REDACTED]", text)
            pr = client.request("prompts/get", {"name": "p01-extract-ac", "arguments": {"request_id": card["id"]}})
            pr_text = pr["result"]["messages"][0]["content"]["text"]
            self.assertNotIn(fake_tok, pr_text)
            self.assertIn("[REDACTED]", pr_text)
        trace_text = self.trace_path.read_text(encoding="utf-8")
        self.assertNotIn(fake_tok, trace_text)
        self.assertIn('"event": "resource_read"', trace_text)
        self.assertIn('"event": "prompt_get"', trace_text)

    def test_loop_guard_blocks_alternating_ab_loop_and_backoff_honors_retry_after(self):
        guard = LoopGuard(max_identical=3, window_size=10)
        for _ in range(3):
            self.assertIsNone(guard.check_and_record("get_request", {"request_id": "REQ-001"}))
            self.assertIsNone(guard.check_and_record("search_standards", {"query": "GATE-01"}))
        err = guard.check_and_record("get_request", {"request_id": "REQ-001"})
        self.assertIsNotNone(err)
        self.assertIn("Infinite-loop guard", err or "")

        self.assertEqual(compute_backoff_delay(0, jitter=1.0), 0.5)
        self.assertEqual(compute_backoff_delay(2, jitter=1.0), 2.0)
        self.assertEqual(compute_backoff_delay(10, max_seconds=8.0, jitter=1.0), 8.0)
        self.assertEqual(compute_backoff_delay(0, retry_after=3.5), 3.5)

    def test_idempotency_persists_across_mcp_server_restart(self):
        from factory import Factory

        f = Factory(self.db_path)
        card = f.create(
            {
                "title": "Thêm phím tắt tìm kiếm",
                "type": "feature",
                "description": "Người dùng muốn bấm phím / để đưa con trỏ vào ô tìm kiếm trên bảng.",
                "user_value": "Tìm thẻ nhanh hơn.",
                "acceptance_criteria": ["Bấm / thì focus ô tìm kiếm", "Không ảnh hưởng khi đang gõ trong ô nhập"],
                "constraints": ["Chỉ sửa phía frontend"],
                "affected_areas": ["web-ui"],
            }
        )
        f.update(card["id"], {"spec": "Spec đã lưu cho kiểm thử restart idempotency."})

        with self._client(role="operator") as op1:
            op1.initialize()
            first = op1.request(
                "tools/call",
                {"name": "move_request", "arguments": {"request_id": card["id"], "station": "build", "idempotency_key": "restart-key-1"}},
            )
            self.assertFalse(first["result"]["isError"])
            self.assertFalse(json.loads(first["result"]["content"][0]["text"])["idempotent_replay"])

        # New server subprocess -> must still replay from SQLite!
        with self._client(role="operator") as op2:
            op2.initialize()
            replay = op2.request(
                "tools/call",
                {"name": "move_request", "arguments": {"request_id": card["id"], "station": "build", "idempotency_key": "restart-key-1"}},
            )
            self.assertFalse(replay["result"]["isError"])
            self.assertTrue(json.loads(replay["result"]["content"][0]["text"])["idempotent_replay"])


if __name__ == "__main__":
    unittest.main()
