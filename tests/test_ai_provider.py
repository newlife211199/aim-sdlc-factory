import json
import os
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock


class TestAiProvider(unittest.TestCase):
    def test_parse_agy_json_variants(self):
        from render import ai_provider as AP

        # 1. structured_output envelope
        raw = json.dumps({"status": "success", "structured_output": {"reply": "ok", "n": 2}})
        self.assertEqual(AP.parse_agy_json(raw), {"reply": "ok", "n": 2})

        # 2. response containing fenced JSON
        raw2 = json.dumps({"status": "success", "response": "Kết quả:\n```json\n{\"a\": 1}\n```"})
        self.assertEqual(AP.parse_agy_json(raw2), {"a": 1})

        # 3. noisy stdout with log lines before JSON envelope
        raw3 = "I1207 server starting\n{\"status\": \"ok\", \"result\": \"{\\\"k\\\": \\\"v\\\"}\"}\n"
        self.assertEqual(AP.parse_agy_json(raw3), {"k": "v"})

        # 4. error envelope raises ProviderError
        with self.assertRaises(AP.ProviderError):
            AP.parse_agy_json(json.dumps({"is_error": True, "result": "quota exceeded"}))

    def test_context_propagates_through_jobctl_wrap(self):
        from render import ai_provider as AP
        from render import jobctl as JC

        with AP.use("agy", "gemini-3-pro"):
            self.assertEqual(AP.current_provider(), "agy")
            self.assertEqual(AP.current_agy_model(), "gemini-3-pro")

            def worker():
                return (AP.current_provider(), AP.current_agy_model())

            with ThreadPoolExecutor(max_workers=2) as ex:
                got = ex.submit(JC.wrap(worker)).result()
            self.assertEqual(got, ("agy", "gemini-3-pro"))

        # Outside context returns to default
        self.assertNotEqual(AP.current_agy_model(), "gemini-3-pro")

    def test_run_agy_strips_claude_alias_and_adds_image_dirs(self):
        from render import ai_provider as AP

        captured = {}

        def fake_run(cmd, input=None, **kw):
            captured["cmd"] = cmd
            captured["input"] = input
            return subprocess.CompletedProcess(
                cmd, 0,
                stdout=json.dumps({"status": "success", "structured_output": {"ok": True}}),
                stderr="",
            )

        with tempfile.TemporaryDirectory() as td:
            img = os.path.join(td, "scene1.jpg")
            with open(img, "wb") as f:
                f.write(b"\xff\xd8\xff\xd9")

            with mock.patch.object(AP, "agy_bin", return_value="/usr/local/bin/agy"), \
                 mock.patch("render.jobctl.run", side_effect=fake_run):
                out, who = AP.run_structured(
                    "SYS RULES",
                    "USER PROMPT",
                    {"type": "object", "properties": {"ok": {"type": "boolean"}}},
                    images=[("Cảnh 1", img)],
                    model="sonnet",  # Claude alias — must NOT be passed to agy
                    provider="agy",
                    agy_model="gemini-3-flash",
                )

        self.assertEqual(out, {"ok": True})
        self.assertIn("Antigravity", who)
        cmd = captured["cmd"]
        self.assertNotIn("sonnet", cmd)
        self.assertIn("--model", cmd)
        self.assertEqual(cmd[cmd.index("--model") + 1], "gemini-3-flash")
        self.assertIn("--add-dir", cmd)
        self.assertIn(os.path.abspath(td), cmd)
        self.assertIn("--mode", cmd)
        prompt_args = [a for a in cmd if isinstance(a, str) and a.startswith("-p=")]
        self.assertEqual(len(prompt_args), 1)
        self.assertIn("SYS RULES", prompt_args[0])
        self.assertIn(img, prompt_args[0])


if __name__ == "__main__":
    unittest.main()
