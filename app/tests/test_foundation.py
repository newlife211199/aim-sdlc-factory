from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.db import Database
from app.doctor import find_binary, find_vietnamese_font, run_doctor
from app.secrets import scrub_secrets


class TestFoundation(unittest.TestCase):
    def test_scrub_secrets_redacts_keys_and_tokens(self) -> None:
        payload = {
            "api_key": "super-secret-value",
            "note": "Authorization: Bearer abcdef1234567890 and AIzaSyDummyKey123456",
            "nested": [{"token": "ghp_1234567890abcdef", "text": "sk-abcdefghij1234"}],
            "safe": "hello",
        }
        cleaned = scrub_secrets(payload)
        self.assertEqual(cleaned["api_key"], "[REDACTED]")
        self.assertNotIn("abcdef1234567890", cleaned["note"])
        self.assertNotIn("AIzaSyDummyKey123456", cleaned["note"])
        self.assertEqual(cleaned["nested"][0]["token"], "[REDACTED]")
        self.assertNotIn("sk-abcdefghij1234", cleaned["nested"][0]["text"])
        self.assertEqual(cleaned["safe"], "hello")

    def test_database_wal_schema_and_next_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "video_factory.db")
            db.init_schema()
            self.assertEqual(db.next_id("BATCH", "batches"), "BATCH-001")
            db.execute(
                """
                INSERT INTO batches (id, prompt, render_mode, palette, voice, ai_provider, max_videos, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("BATCH-001", "Test", "card", "cream", "silent", "mock", 1, "2026-12-27T00:00:00+00:00"),
            )
            self.assertEqual(db.next_id("BATCH", "batches"), "BATCH-002")
            row = db.fetchone("SELECT id, prompt FROM batches WHERE id = ?", ("BATCH-001",))
            self.assertIsNotNone(row)
            assert row is not None
            self.assertEqual(row["prompt"], "Test")
            mode_row = db.fetchone("PRAGMA journal_mode")
            self.assertIsNotNone(mode_row)
            assert mode_row is not None
            self.assertEqual(str(mode_row[0]).lower(), "wal")

    def test_doctor_never_exposes_secret_values(self) -> None:
        fake_env = {
            "PATH": os.environ.get("PATH", ""),
            "GEMINI_API_KEY": "AIzaSySecretDoNotLeak12345",
            "AI_API_KEY": "sk-secret-do-not-leak-99999",
            "AI_API_BASE_URL": "http://127.0.0.1:11434/v1",
            "AI_MODEL": "llama3",
        }
        report = run_doctor(env=fake_env)
        rendered = repr(report)
        self.assertNotIn("AIzaSySecretDoNotLeak12345", rendered)
        self.assertNotIn("sk-secret-do-not-leak-99999", rendered)
        self.assertTrue(report["ai_providers"]["gemini"]["available"])
        self.assertTrue(report["ai_providers"]["openai-compat"]["available"])
        self.assertIn("ffmpeg", report["tools"])
        self.assertIn("font", report["tools"])

    def test_find_binary_prefers_env_override_and_font_respects_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "fake_ffmpeg"
            fake_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            fake_bin.chmod(0o755)
            fake_font = Path(tmp) / "custom.ttf"
            fake_font.write_bytes(b"font")
            env = {"FFMPEG_BIN": str(fake_bin), "FONT_PATH": str(fake_font)}
            self.assertEqual(find_binary("ffmpeg", "FFMPEG_BIN", env=env), str(fake_bin))
            self.assertEqual(find_vietnamese_font(env=env), str(fake_font))

    def test_find_binary_falls_back_to_which(self) -> None:
        with mock.patch("app.doctor.shutil.which", return_value="/usr/local/bin/ffmpeg") as which_mock:
            self.assertEqual(find_binary("ffmpeg", "FFMPEG_BIN", env={}), "/usr/local/bin/ffmpeg")
            self.assertEqual(which_mock.call_args.kwargs.get("path"), "")


if __name__ == "__main__":
    unittest.main()
