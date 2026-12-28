import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from render import museai, proc_ctl


class TestProcCtl(unittest.TestCase):
    def test_spawn_kwargs_posix(self):
        with mock.patch.object(proc_ctl.os, "name", "posix"):
            self.assertEqual(proc_ctl.spawn_kwargs(detached=True), {"start_new_session": True})
            self.assertEqual(proc_ctl.spawn_kwargs(detached=False), {})

    def test_spawn_kwargs_windows(self):
        with mock.patch.object(proc_ctl.os, "name", "nt"):
            kw = proc_ctl.spawn_kwargs(detached=True, no_window=True)
            self.assertIn("creationflags", kw)
            self.assertTrue(kw["creationflags"] & 0x00000200)
            self.assertTrue(kw["creationflags"] & 0x08000000)

            kw_gui = proc_ctl.spawn_kwargs(detached=True, no_window=False)
            self.assertTrue(kw_gui["creationflags"] & 0x00000200)
            self.assertFalse(kw_gui["creationflags"] & 0x08000000)

    def test_kill_tree_windows_uses_taskkill(self):
        with mock.patch.object(proc_ctl.os, "name", "nt"), \
             mock.patch.object(proc_ctl.subprocess, "run") as run_mock:
            proc_ctl.kill_tree(4321, force=True)
            run_mock.assert_called_once()
            cmd = run_mock.call_args[0][0]
            self.assertEqual(cmd, ["taskkill", "/PID", "4321", "/T", "/F"])

    def test_kill_tree_posix_kills_real_subprocess(self):
        if os.name == "nt":
            self.skipTest("POSIX only")
        p = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            **proc_ctl.spawn_kwargs(detached=True),
        )
        try:
            self.assertIsNone(p.poll())
            proc_ctl.kill_tree(p.pid, force=True)
            rc = p.wait(timeout=3)
            self.assertIsNotNone(rc)
        finally:
            if p.poll() is None:
                p.kill()

    def test_find_chrome_env_override_and_windows_default(self):
        with mock.patch.dict(os.environ, {"VIDEO_TOOL_CHROME": "/custom/chrome"}):
            self.assertEqual(museai.find_chrome(), "/custom/chrome")
        with mock.patch.dict(os.environ, {}, clear=True), \
             mock.patch.object(museai.os, "name", "nt"), \
             mock.patch.object(museai.os.path, "exists", return_value=False):
            p = museai.find_chrome()
            self.assertTrue(p.lower().endswith("chrome.exe"))


class TestHealthIncludesPid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.mkdtemp(prefix="vtf_health_test_")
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

    def test_health_returns_pid(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["pid"], os.getpid())


if __name__ == "__main__":
    unittest.main()
