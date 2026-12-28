import importlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

from fastapi.testclient import TestClient

from render import voice as V


class TestVoiceRetry(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="vtf_voice_test_")

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def test_edge_tts_uses_equals_form_and_retries_until_success(self):
        out_path = os.path.join(self.td, "s01.mp3")
        cmds = []

        def fake_run(cmd, check=False, capture_output=False, text=False, timeout=None):
            cmds.append(cmd)
            if len(cmds) == 1:
                with open(out_path, "wb") as f:
                    f.write(b"tiny")
                return mock.Mock(returncode=1, stderr="transient WS error", stdout="")
            with open(out_path, "wb") as f:
                f.write(b"x" * 2048)
            return mock.Mock(returncode=0, stderr="", stdout="")

        err_buf = io.StringIO()
        with mock.patch("render.voice.subprocess.run", side_effect=fake_run), \
             mock.patch("render.voice.time.sleep") as mock_sleep, \
             mock.patch("render.voice.random.uniform", return_value=0.0), \
             mock.patch("render.generic.audio_dur", return_value=4.2), \
             redirect_stderr(err_buf):
            status, dur = V.make_voice("- Xin chào", out_path, voice="vi-VN-NamMinhNeural", rate="-5%")

        self.assertEqual(status, "edge_tts")
        self.assertEqual(dur, 4.2)
        self.assertEqual(len(cmds), 2)
        self.assertIn("--voice=vi-VN-NamMinhNeural", cmds[0])
        self.assertIn("--text=- Xin chào", cmds[0])
        self.assertIn("--rate=-5%", cmds[0])
        self.assertIn(f"--write-media={out_path}", cmds[0])
        mock_sleep.assert_called_once_with(1.5)
        self.assertIn("attempt 1/3 failed", err_buf.getvalue())
        self.assertIn("transient WS error", err_buf.getvalue())

    def test_edge_tts_falls_back_after_three_failures_with_backoff_and_logging(self):
        out_path = os.path.join(self.td, "s02.mp3")
        err_buf = io.StringIO()

        def fake_run(cmd, check=False, capture_output=False, text=False, timeout=None):
            return mock.Mock(returncode=1, stderr="network down", stdout="")

        with mock.patch("render.voice.subprocess.run", side_effect=fake_run), \
             mock.patch("render.voice.time.sleep") as mock_sleep, \
             mock.patch("render.voice.random.uniform", return_value=0.0), \
             mock.patch("render.voice.silent_mp3", return_value=3.5) as mock_silent, \
             redirect_stderr(err_buf):
            status, dur = V.make_voice("Kiểm tra fallback", out_path, voice="vi-VN-NamMinhNeural")

        self.assertEqual(status, "silent_sample")
        self.assertEqual(dur, 3.5)
        self.assertEqual([c.args[0] for c in mock_sleep.call_args_list], [1.5, 3.0])
        mock_silent.assert_called_once()
        logs = err_buf.getvalue()
        self.assertIn("attempt 1/3 failed", logs)
        self.assertIn("attempt 2/3 failed", logs)
        self.assertIn("attempt 3/3 failed", logs)
        self.assertIn("network down", logs)

    def test_sentence_split_recovers_when_full_text_hits_no_audio_received(self):
        out_path = os.path.join(self.td, "s04.mp3")
        seen_texts = []

        def fake_run(cmd, check=False, capture_output=False, text=False, timeout=None):
            if cmd[0] == "edge-tts":
                txt = next(a.split("=", 1)[1] for a in cmd if a.startswith("--text="))
                out = next(a.split("=", 1)[1] for a in cmd if a.startswith("--write-media="))
                seen_texts.append(txt)
                # Full multi-sentence string fails like Microsoft NoAudioReceived; short sentences succeed
                if len(seen_texts) == 1:
                    return mock.Mock(returncode=1, stderr="NoAudioReceived", stdout="")
                with open(out, "wb") as f:
                    f.write(b"a" * 2048)
                return mock.Mock(returncode=0, stderr="", stdout="")
            # ffmpeg concat writes combined output file
            with open(cmd[-1], "wb") as f:
                f.write(b"c" * 4096)
            return mock.Mock(returncode=0, stderr="", stdout="")

        err_buf = io.StringIO()
        with mock.patch("render.voice.subprocess.run", side_effect=fake_run), \
             mock.patch("render.voice.time.sleep"), \
             mock.patch("render.generic.audio_dur", return_value=6.1), \
             redirect_stderr(err_buf):
            status, dur = V.make_voice(
                "Câu một ngắn gọn. Câu hai dài 3.5 mét rõ ràng! Câu ba kết thúc.",
                out_path,
                voice="vi-VN-NamMinhNeural",
            )

        self.assertEqual(status, "edge_tts")
        self.assertEqual(dur, 6.1)
        self.assertEqual(len(seen_texts), 4)
        self.assertEqual(seen_texts[1], "Câu một ngắn gọn.")
        self.assertEqual(seen_texts[2], "Câu hai dài 3.5 mét rõ ràng!")
        self.assertEqual(seen_texts[3], "Câu ba kết thúc.")


class TestProjectPosterDeleteAndRevoiceApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.mkdtemp(prefix="vtf_proj_api_")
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

    def _create_project(self, title="Test P0 video"):
        r = self.client.post("/api/projects", json={"title": title})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["id"]

    def test_poster_path_precedence_and_delete_guards_and_cleanup(self):
        pid = self._create_project("Poster & delete")
        pdir = os.path.join(self.td, "projects", pid)
        os.makedirs(os.path.join(pdir, "frames"), exist_ok=True)

        # No poster files yet
        proj = self.client.get(f"/api/projects/{pid}").json()
        self.assertIsNone(proj["poster_path"])

        # Fallback to frames/frame1.jpg
        with open(os.path.join(pdir, "frames", "frame1.jpg"), "wb") as f:
            f.write(b"jpg1")
        listed = {p["id"]: p for p in self.client.get("/api/projects").json()}
        self.assertEqual(listed[pid]["poster_path"], f"data/projects/{pid}/frames/frame1.jpg")

        # Prefer cover_9x16.jpg when present
        with open(os.path.join(pdir, "cover_9x16.jpg"), "wb") as f:
            f.write(b"cover")
        listed = {p["id"]: p for p in self.client.get("/api/projects").json()}
        self.assertEqual(listed[pid]["poster_path"], f"data/projects/{pid}/cover_9x16.jpg")

        # Guard: 409 when a job is running
        con = self.app_mod.db()
        con.execute("INSERT INTO jobs(id, project_id, step, status, progress, message, updated_at) "
                    "VALUES('jrun1', ?, 'render', 'running', 50, 'running', 1.0)", (pid,))
        con.commit()
        con.close()
        self.assertEqual(self.client.delete(f"/api/projects/{pid}").status_code, 409)

        # Clear job, test 409 when publishing post exists
        con = self.app_mod.db()
        con.execute("UPDATE jobs SET status='done' WHERE id='jrun1'")
        con.execute("INSERT INTO posts(project_id, platform, status) VALUES(?, 'youtube', 'publishing')", (pid,))
        con.commit()
        con.close()
        self.assertEqual(self.client.delete(f"/api/projects/{pid}").status_code, 409)

        # Clear post, delete should succeed and clean directory + DB rows + loose episode
        con = self.app_mod.db()
        con.execute("UPDATE posts SET status='posted' WHERE project_id=?", (pid,))
        ep_id = con.execute("SELECT episode_id FROM projects WHERE id=?", (pid,)).fetchone()["episode_id"]
        con.commit()
        con.close()

        r_del = self.client.delete(f"/api/projects/{pid}")
        self.assertEqual(r_del.status_code, 200, r_del.text)
        self.assertFalse(os.path.exists(pdir))
        self.assertEqual(self.client.get(f"/api/projects/{pid}").status_code, 404)
        con = self.app_mod.db()
        self.assertIsNone(con.execute("SELECT 1 FROM jobs WHERE project_id=?", (pid,)).fetchone())
        self.assertIsNone(con.execute("SELECT 1 FROM posts WHERE project_id=?", (pid,)).fetchone())
        self.assertIsNone(con.execute("SELECT 1 FROM episodes WHERE id=?", (ep_id,)).fetchone())
        con.close()

    def test_voice_rebuild_guards_and_fast_remux(self):
        pid = self._create_project("Revoice test")
        pdir = os.path.join(self.td, "projects", pid)
        segs_dir = os.path.join(pdir, "segs")
        narr_dir = os.path.join(pdir, "narr")
        os.makedirs(segs_dir, exist_ok=True)
        os.makedirs(narr_dir, exist_ok=True)

        # Missing segs -> 409
        self.assertEqual(self.client.post(f"/api/projects/{pid}/voice-rebuild", json={}).status_code, 409)

        # Write 1-scene script & tiny 1080x1920 1.2s seg + silent mp3 + qc.json
        con = self.app_mod.db()
        con.execute("UPDATE projects SET script_json=?, status='done', voice_status='silent_sample' WHERE id=?",
                    (json.dumps([{"title": "Cảnh 1", "text": "Xin chào test"}]), pid))
        con.commit()
        con.close()
        seg1 = os.path.join(segs_dir, "s01.mp4")
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y",
             "-f", "lavfi", "-i", "color=c=white:s=1080x1920:r=30:d=1.2",
             "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo:d=1.2",
             "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-shortest", seg1],
            check=True,
        )
        mp3_1 = os.path.join(narr_dir, "s01.mp3")
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y",
             "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
             "-t", "1.0", "-c:a", "libmp3lame", "-q:a", "4", mp3_1],
            check=True,
        )
        with open(os.path.join(pdir, "qc.json"), "w", encoding="utf-8") as f:
            json.dump({"ok": True, "voice_status": "silent_sample", "flat_scenes": [],
                       "scene_durations": [1.2], "music": None, "build": {"voice": "vi-VN-NamMinhNeural"}}, f)

        # Explicit silent voice -> 400
        self.assertEqual(self.client.post(f"/api/projects/{pid}/voice-rebuild", json={"voice": "silent"}).status_code, 400)

        # Fake TTS generating a real audible 1.8s tone (> 1.2s seg duration, exercises tpad extension)
        def fake_make_voice(text, out_path, voice=None, rate=None, retries=3, retry_budget=None):
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y",
                 "-f", "lavfi", "-i", "sine=frequency=440:duration=1.8",
                 "-ar", "44100", "-ac", "2", "-c:a", "libmp3lame", "-q:a", "3", out_path],
                check=True,
            )
            return "edge_tts", 1.8

        with mock.patch("render.voice.make_voice", side_effect=fake_make_voice):
            r = self.client.post(f"/api/projects/{pid}/voice-rebuild", json={})

        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["voice_status"], "edge_tts")
        self.assertEqual(data["silent_scenes"], [])
        self.assertGreaterEqual(data["duration_s"], 2.2)
        self.assertTrue(os.path.isfile(os.path.join(pdir, "video.mp4")))
        self.assertTrue(os.path.isfile(os.path.join(pdir, "video_voice.mp4")))
        with open(os.path.join(pdir, "qc.json"), encoding="utf-8") as f:
            qc = json.load(f)
        self.assertEqual(qc["voice_status"], "edge_tts")
        self.assertEqual(qc["silent_scenes"], [])
        proj = self.client.get(f"/api/projects/{pid}").json()
        self.assertEqual(proj["voice_status"], "edge_tts")


if __name__ == "__main__":
    unittest.main()
