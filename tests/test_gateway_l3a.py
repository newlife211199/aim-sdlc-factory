import importlib
import os
import shutil
import tempfile
import unittest

from fastapi.testclient import TestClient

from render import gateway as GW


class TestGatewayUnit(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="vtf_gw_test_")
        self._old_env = os.environ.get(GW.KILL_SWITCH_ENV)
        os.environ.pop(GW.KILL_SWITCH_ENV, None)

    def tearDown(self):
        if self._old_env is None:
            os.environ.pop(GW.KILL_SWITCH_ENV, None)
        else:
            os.environ[GW.KILL_SWITCH_ENV] = self._old_env
        shutil.rmtree(self.td, ignore_errors=True)

    def test_retry_decision_table_and_unknown_fails_fast(self):
        self.assertEqual(GW.retry_decision("transient_tts")["max_attempts"], 3)
        self.assertEqual(GW.retry_decision("transient_tts")["backoff_s"], [1.5, 3.0])
        self.assertEqual(GW.retry_decision("irreversible_external_publish")["max_attempts"], 1)
        self.assertEqual(GW.retry_decision("user_cancelled_or_kill_switch")["max_attempts"], 0)
        unk = GW.retry_decision("some_unknown_error")
        self.assertEqual(unk["max_attempts"], 1)
        self.assertEqual(unk["on_exhausted"], "fail_fast_unknown_error_class")

    def test_kill_switch_env_file_and_corrupt_fail_closed(self):
        self.assertFalse(GW.kill_switch_state(self.td)["enabled"])

        os.environ[GW.KILL_SWITCH_ENV] = "1"
        ks_env = GW.kill_switch_state(self.td)
        self.assertTrue(ks_env["enabled"])
        self.assertIn("env:", ks_env["source"])
        os.environ.pop(GW.KILL_SWITCH_ENV, None)

        GW.set_kill_switch(self.td, True, "maintenance")
        ks_file = GW.kill_switch_state(self.td)
        self.assertTrue(ks_file["enabled"])
        self.assertEqual(ks_file["reason"], "maintenance")

        with open(os.path.join(self.td, GW.KILL_SWITCH_FILE), "w", encoding="utf-8") as f:
            f.write("{not valid json")
        ks_bad = GW.kill_switch_state(self.td)
        self.assertTrue(ks_bad["enabled"])
        self.assertIn("corrupt-fail-closed", ks_bad["source"])


class TestGatewayAndReadinessApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.mkdtemp(prefix="vtf_l3a_api_")
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        shutil.copy2(os.path.join(repo, "data", "seed_topics.json"), os.path.join(cls.td, "seed_topics.json"))
        cls._old_data_dir = os.environ.get("VIDEO_TOOL_DATA_DIR")
        os.environ["VIDEO_TOOL_DATA_DIR"] = cls.td
        import backend.app as app_mod
        cls.app_mod = importlib.reload(app_mod)
        cls.client = TestClient(cls.app_mod.app, client=("127.0.0.1", 50000))
        cls.remote_client = TestClient(cls.app_mod.app, client=("203.0.113.10", 50000))

    @classmethod
    def tearDownClass(cls):
        if cls._old_data_dir is None:
            os.environ.pop("VIDEO_TOOL_DATA_DIR", None)
        else:
            os.environ["VIDEO_TOOL_DATA_DIR"] = cls._old_data_dir
        shutil.rmtree(cls.td, ignore_errors=True)

    def test_readiness_and_kill_switch_enforcement(self):
        r = self.client.get("/api/system/readiness")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["status"], "ready")
        for key in ("owner", "kill_switch", "pinned_models", "slos", "retry_policy", "rollback", "docs"):
            self.assertIn(key, d)

        # Remote client or missing CSRF header blocked by require_local (defense in depth)
        self.assertEqual(self.remote_client.post("/api/system/kill-switch", json={"enabled": True}).status_code, 403)
        self.assertEqual(self.client.post("/api/system/kill-switch", json={"enabled": True}).status_code, 403)

        hdr = {"X-Xuong-Agent": "1"}
        # Reject non-boolean enabled
        self.assertEqual(self.client.post("/api/system/kill-switch", json={"enabled": "yes"}, headers=hdr).status_code, 400)

        # Create a test project
        pid = self.client.post("/api/projects", json={"title": "Kill switch check"}).json()["id"]

        # Enable kill switch -> blocks auto, voice-rebuild, publish with HTTP 503
        r_on = self.client.post("/api/system/kill-switch", json={"enabled": True, "reason": "Test halt"}, headers=hdr)
        self.assertEqual(r_on.status_code, 200)
        self.assertTrue(r_on.json()["kill_switch"]["enabled"])

        r_ready = self.client.get("/api/system/readiness").json()
        self.assertFalse(r_ready["ok"])
        self.assertEqual(r_ready["status"], "halted_by_kill_switch")

        self.assertEqual(self.client.post(f"/api/projects/{pid}/auto").status_code, 503)
        self.assertEqual(self.client.post(f"/api/projects/{pid}/voice-rebuild", json={}).status_code, 503)
        self.assertEqual(
            self.client.post(f"/api/projects/{pid}/publish", json={"platforms": ["youtube"]}, headers=hdr).status_code,
            503,
        )

        # Disable kill switch -> readiness returns ready again
        r_off = self.client.post("/api/system/kill-switch", json={"enabled": False, "reason": "Resolved"}, headers=hdr)
        self.assertEqual(r_off.status_code, 200)
        self.assertTrue(self.client.get("/api/system/readiness").json()["ok"])


if __name__ == "__main__":
    unittest.main()
