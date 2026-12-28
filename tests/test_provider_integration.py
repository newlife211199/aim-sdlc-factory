import unittest
from unittest import mock


class TestProviderIntegration(unittest.TestCase):
    def test_buildcfg_provider_and_agy_model_inheritance(self):
        from render import buildcfg as B

        self.assertIn("ai_provider", B.OPTIONS)
        self.assertIn("agy_model", B.OPTIONS)

        eff, src = B.resolve(
            {"ai_provider": "agy", "agy_model": "gemini-2.5-pro"},
            series_raw='{"agy_model": "gemini-3-flash"}',
            project_raw='{"ai_provider": "claude"}',
        )
        self.assertEqual(eff["ai_provider"], "claude")
        self.assertEqual(src["ai_provider"], "video")
        self.assertEqual(eff["agy_model"], "gemini-3-flash")
        self.assertEqual(src["agy_model"], "series")

        with self.assertRaises(ValueError):
            B.norm({"ai_provider": "unknown_cli"})

        self.assertEqual(B.norm({"agy_model": "gemini-3.7-flash-low"}), {"agy_model": "gemini-3.7-flash-low"})

    def test_ideas_chat_delegates_to_ai_provider(self):
        from render import ai_provider as AP
        from render import ideas_chat as IC

        with mock.patch.object(AP, "run_structured", return_value=({"ok": 1}, "Antigravity CLI")) as m:
            out, who = IC._run_claude("sys", "hi", {"type": "object"}, provider="agy", agy_model="gemini-3-pro")
        self.assertEqual(out, {"ok": 1})
        self.assertEqual(who, "Antigravity CLI")
        self.assertEqual(m.call_args.kwargs["provider"], "agy")

        with mock.patch.object(AP, "run_structured", side_effect=AP.ProviderError(503, "missing agy")):
            with self.assertRaises(IC.ChatError) as ctx:
                IC._run_claude("sys", "hi", {"type": "object"}, provider="agy")
        self.assertEqual(ctx.exception.status, 503)

    def test_agent_runner_session_codec_and_agy_result(self):
        from render import agent_runner as AR

        self.assertEqual(AR.parse_session("abc-123"), ("claude", "abc-123"))
        self.assertEqual(AR.parse_session("claude:uuid-1"), ("claude", "uuid-1"))
        self.assertEqual(AR.parse_session("agy:conv-9"), ("agy", "conv-9"))
        self.assertEqual(AR.encode_session("agy", "conv-9"), "agy:conv-9")

        res = AR.extract_agy_result(
            {"type": "result", "structured_output": {"reply": "Đã sửa xong", "needs_restart": True}},
            code_py=["backend/app.py"],
        )
        self.assertEqual(res["reply"], "Đã sửa xong")
        self.assertTrue(res["needs_restart"])

        res2 = AR.extract_agy_result(
            {"type": "result", "response": '{"reply": "Xong rồi", "needs_restart": false}'},
            code_py=[],
        )
        self.assertEqual(res2["reply"], "Xong rồi")
        self.assertFalse(res2["needs_restart"])


if __name__ == "__main__":
    unittest.main()
