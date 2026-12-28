import importlib
import os
import shutil
import tempfile
import unittest
from fastapi.testclient import TestClient


class TestProvidersApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.mkdtemp(prefix="vtf_api_test_")
        # Copy seed_topics.json so init_db works cleanly in isolated temp dir
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        shutil.copy2(os.path.join(repo, "data", "seed_topics.json"), os.path.join(cls.td, "seed_topics.json"))
        cls._old_data_dir = os.environ.get("VIDEO_TOOL_DATA_DIR")
        os.environ["VIDEO_TOOL_DATA_DIR"] = cls.td
        import backend.app as app_mod
        cls.app_mod = importlib.reload(app_mod)
        cls.client = TestClient(cls.app_mod.app)

    @classmethod
    def tearDownClass(cls):
        if cls._old_data_dir is None:
            os.environ.pop("VIDEO_TOOL_DATA_DIR", None)
        else:
            os.environ["VIDEO_TOOL_DATA_DIR"] = cls._old_data_dir
        shutil.rmtree(cls.td, ignore_errors=True)

    def test_providers_and_settings_endpoints(self):
        r = self.client.get("/api/providers")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertIn(d["default_provider"], ("claude", "agy"))
        self.assertIn("claude", d)
        self.assertIn("agy", d)

        # Reject invalid ai_provider
        r_bad = self.client.put("/api/settings", json={"ai_provider": "bogus"})
        self.assertEqual(r_bad.status_code, 400)

        # Save valid agy settings
        r_ok = self.client.put("/api/settings", json={"ai_provider": "agy", "agy_model": "gemini-3-pro"})
        self.assertEqual(r_ok.status_code, 200)

        s = self.client.get("/api/settings").json()
        self.assertEqual(s["ai_provider"], "agy")
        self.assertEqual(s["agy_model"], "gemini-3-pro")

        opts = self.client.get("/api/build/options").json()
        self.assertEqual(opts["defaults"]["ai_provider"], "agy")
        self.assertEqual(opts["defaults"]["agy_model"], "gemini-3-pro")
        self.assertIn("ai_provider", opts["options"])
        self.assertIn("agy_model", opts["options"])

        # Switch back to claude
        self.assertEqual(self.client.put("/api/settings", json={"ai_provider": "claude", "agy_model": ""}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
