from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from app.ai_provider import MockAIProvider
from app.video_factory import FactoryError, VideoFactory


def _script_payload() -> dict:
    text = (
        "Khi hỏi AI một câu, mô hình tách văn bản thành mảnh nhỏ rồi tính xác suất "
        "mảnh tiếp theo phù hợp nhất."
    )
    return {
        "hook": "AI không thực sự hiểu câu bạn hỏi.",
        "scenes": [
            {"index": i, "title": f"CẢNH {i}", "text": text, "caption": f"Ý chính {i}"}
            for i in range(1, 7)
        ],
    }


def _make_provider(_: str) -> MockAIProvider:
    def _handle(_system: str, prompt: str, schema: dict) -> dict:
        required = set(schema.get("required") or [])
        if "videos" in required:
            videos = [
                {
                    "title": "Token hóa",
                    "topic": "Cách LLM chia từ",
                    "audience": "Người mới",
                    "goal": "Hiểu token",
                },
                {
                    "title": "Attention",
                    "topic": "Cơ chế chú ý",
                    "audience": "Người mới",
                    "goal": "Hiểu attention",
                },
            ]
            if "max_videos): 1" in prompt:
                return {"videos": videos[:1]}
            return {"videos": videos}
        return _script_payload()

    return MockAIProvider(handler=_handle)


def _fake_voice(script, out_dir, voice, **kwargs):
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "voice": voice,
        "voice_status": "silent_chosen",
        "segments": [
            {
                "index": i,
                "path": f"audio/scene_{i:02d}.mp3",
                "status": "silent_chosen",
                "duration_s": 2.5,
            }
            for i in range(1, 7)
        ],
    }
    (out_dir / "voice_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return meta


def _fake_render(script, scenes, voice_meta, out_dir, **kwargs):
    (out_dir / "video.mp4").write_bytes(b"mp4")
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for i in range(1, 7):
        fp = frames_dir / f"frame_{i:02d}.png"
        fp.write_bytes(b"png")
        frames.append(f"frames/{fp.name}")
    return {"video_path": str(out_dir / "video.mp4"), "frames": frames}


def _fake_qc(project_dir, script, voice_meta, **kwargs):
    qc = {
        "project_id": project_dir.name,
        "passed": True,
        "width": 1080,
        "height": 1920,
        "fps": 30.0,
        "video_codec": "h264",
        "audio_codec": "aac",
        "duration_s": 15.0,
        "voice_status": "silent_chosen",
        "frames": [f"frames/frame_{i:02d}.png" for i in range(1, 7)],
        "warnings": [],
        "errors": [],
    }
    (project_dir / "qc.json").write_text(json.dumps(qc), encoding="utf-8")
    return qc


class TestVideoFactory(unittest.TestCase):
    def _build_factory(self, tmp: str, provider_factory=None) -> VideoFactory:
        root = Path(tmp)
        return VideoFactory(
            db_path=root / "video_factory.db",
            projects_dir=root / "projects",
            provider_factory=provider_factory or _make_provider,
            cairo_checker=lambda: False,
            env={},
        )

    def _create_single(self, factory: VideoFactory) -> str:
        batch = factory.create_batch(
            {
                "prompt": "1 video",
                "render_mode": "card",
                "palette": "cream",
                "voice": "silent",
                "ai_provider": "mock",
                "max_videos": 1,
            }
        )
        return batch["project_ids"][0]

    def test_create_batch_run_pipeline_and_human_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            factory = self._build_factory(tmp)
            batch = factory.create_batch(
                {
                    "prompt": "Làm 2 video giải thích LLM",
                    "render_mode": "card",
                    "palette": "cream",
                    "voice": "silent",
                    "ai_provider": "mock",
                    "max_videos": 2,
                }
            )
            self.assertEqual(len(batch["project_ids"]), 2)
            vid = batch["project_ids"][0]
            self.assertTrue((Path(tmp) / "projects" / vid / "brief.json").is_file())

            with self.assertRaises(FactoryError) as gate_err:
                factory.review_project(vid, "approve", "Hoang", "Sớm quá")
            self.assertEqual(gate_err.exception.status_code, 409)

            with mock.patch("app.video_factory.synthesize_voice", side_effect=_fake_voice):
                with mock.patch("app.video_factory.render_video", side_effect=_fake_render):
                    with mock.patch("app.video_factory.run_qc", side_effect=_fake_qc):
                        job = factory.enqueue_run(vid, from_step="script", sync=True)

            self.assertEqual(job["status"], "completed")
            project = factory.get_project(vid)
            self.assertEqual(project["status"], "in_review")
            self.assertEqual(project["qc"]["passed"], True)
            self.assertEqual(factory.get_job(job["id"])["status"], "completed")

            approved = factory.review_project(vid, "approve", "Hoang", "Ổn để dùng")
            self.assertEqual(approved["status"], "approved")
            self.assertEqual(approved["reviewer"], "Hoang")

            # Editing script must invalidate scenes, voice, render, qc, and approval
            edited = factory.update_script(vid, _script_payload(), actor="Hoang")
            self.assertEqual(edited["status"], "rework")
            self.assertIsNone(edited["scenes"])
            self.assertIsNone(edited["scenes_at"])
            self.assertIsNone(edited["voice_status"])
            self.assertIsNone(edited["duration_s"])
            self.assertIsNone(edited["rendered_at"])
            self.assertIsNone(edited["qc"])
            self.assertIsNone(edited["qc_passed"])
            self.assertIsNone(edited["qc_at"])
            self.assertIsNone(edited["error_message"])
            self.assertIsNone(edited["reviewed_at"])
            self.assertIsNone(edited["reviewer"])
            self.assertIsNone(edited["review_note"])
            self.assertIsNone(edited["voiced_at"])

            # Verify downstream approval is blocked again after edit
            with self.assertRaises(FactoryError) as reapprove_err:
                factory.review_project(vid, "approve", "Hoang", "Thử duyệt lại")
            self.assertEqual(reapprove_err.exception.status_code, 409)

    def test_resolve_project_file_blocks_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            factory = self._build_factory(tmp)
            vid = self._create_single(factory)
            with self.assertRaises(FactoryError) as err:
                factory.resolve_project_file(vid, "../../secret.txt")
            self.assertEqual(err.exception.status_code, 403)
            with self.assertRaises(FactoryError) as err2:
                factory.resolve_project_file("../evil", "brief.json")
            self.assertEqual(err2.exception.status_code, 403)
            with self.assertRaises(FactoryError) as err_nl:
                factory.resolve_project_file(f"{vid}\n", "brief.json")
            self.assertEqual(err_nl.exception.status_code, 403)
            with self.assertRaises(FactoryError) as err3:
                factory.resolve_project_file(vid, "/etc/passwd")
            self.assertEqual(err3.exception.status_code, 403)
            with self.assertRaises(FactoryError) as err4:
                factory.resolve_project_file(vid, "brief.json\x00.txt")
            self.assertEqual(err4.exception.status_code, 403)

            # Symlink escape outside project directory must be rejected with 403
            secret = Path(tmp) / "outside_secret.txt"
            secret.write_text("top-secret", encoding="utf-8")
            link = Path(tmp) / "projects" / vid / "escape.txt"
            link.symlink_to(secret)
            with self.assertRaises(FactoryError) as err5:
                factory.resolve_project_file(vid, "escape.txt")
            self.assertEqual(err5.exception.status_code, 403)

            # Valid file resolves cleanly
            resolved = factory.resolve_project_file(vid, "brief.json")
            self.assertEqual(resolved, (Path(tmp) / "projects" / vid / "brief.json").resolve())

    def test_review_validation_and_qc_fail_scrubs_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            factory = self._build_factory(tmp)
            vid = self._create_single(factory)

            with self.assertRaises(FactoryError) as err_decision:
                factory.review_project(vid, "ship", "Hoang", "ok")
            self.assertEqual(err_decision.exception.status_code, 400)

            with self.assertRaises(FactoryError) as err_fields:
                factory.review_project(vid, "approve", "   ", "note")
            self.assertEqual(err_fields.exception.status_code, 400)

            with self.assertRaises(FactoryError) as err_note:
                factory.review_project(vid, "rework", "Hoang", "")
            self.assertEqual(err_note.exception.status_code, 400)

            def failing_qc(project_dir, script, voice_meta, **kwargs):
                payload = {
                    "project_id": project_dir.name,
                    "passed": False,
                    "width": 720,
                    "height": 1280,
                    "fps": 24.0,
                    "video_codec": "vp9",
                    "audio_codec": "opus",
                    "duration_s": 10.0,
                    "voice_status": "silent_chosen",
                    "frames": [],
                    "warnings": ["Warn sk-warningsecret123456"],
                    "errors": ["Leak Bearer supersecret123456"],
                }
                (project_dir / "qc.json").write_text(json.dumps(payload), encoding="utf-8")
                return payload

            with mock.patch("app.video_factory.synthesize_voice", side_effect=_fake_voice):
                with mock.patch("app.video_factory.render_video", side_effect=_fake_render):
                    with mock.patch("app.video_factory.run_qc", side_effect=failing_qc):
                        job = factory.enqueue_run(vid, from_step="script", sync=True)

            self.assertEqual(job["status"], "failed")
            self.assertNotIn("supersecret123456", job["error_message"])
            self.assertIn("[REDACTED]", job["error_message"])
            proj = factory.get_project(vid)
            self.assertEqual(proj["status"], "failed")
            self.assertFalse(proj["qc_passed"])
            self.assertNotIn("supersecret123456", proj["error_message"])
            self.assertIn("[REDACTED]", proj["error_message"])
            self.assertNotIn("supersecret123456", json.dumps(proj["qc"]["errors"]))
            self.assertIn("[REDACTED]", json.dumps(proj["qc"]["errors"]))
            self.assertNotIn("sk-warningsecret123456", json.dumps(proj["qc"]["warnings"]))
            self.assertIn("[REDACTED]", json.dumps(proj["qc"]["warnings"]))
            disk_qc = (Path(tmp) / "projects" / vid / "qc.json").read_text(encoding="utf-8")
            self.assertNotIn("supersecret123456", disk_qc)
            self.assertNotIn("sk-warningsecret123456", disk_qc)

            with self.assertRaises(FactoryError) as approve_err:
                factory.review_project(vid, "approve", "Hoang", "Force approve")
            self.assertEqual(approve_err.exception.status_code, 409)

            reworked = factory.review_project(vid, "rework", "Hoang", "Cần sửa")
            self.assertEqual(reworked["status"], "rework")

    def test_exception_scrubs_secrets_and_releases_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            factory = self._build_factory(tmp)
            vid = self._create_single(factory)

            with mock.patch(
                "app.video_factory.synthesize_voice",
                side_effect=RuntimeError("boom sk-1234567890abcdef"),
            ):
                job = factory.enqueue_run(vid, from_step="script", sync=True)

            self.assertEqual(job["status"], "failed")
            self.assertIn("[REDACTED]", job["error_message"])
            self.assertNotIn("sk-1234567890abcdef", job["error_message"])
            proj = factory.get_project(vid)
            self.assertEqual(proj["status"], "failed")
            self.assertNotIn("sk-1234567890abcdef", proj["error_message"])
            self.assertFalse(
                any("sk-1234567890abcdef" in ev["message"] for ev in proj["events"])
            )

            # Lock must be released so another run succeeds
            with mock.patch("app.video_factory.synthesize_voice", side_effect=_fake_voice):
                with mock.patch("app.video_factory.render_video", side_effect=_fake_render):
                    with mock.patch("app.video_factory.run_qc", side_effect=_fake_qc):
                        retry = factory.enqueue_run(vid, from_step="voice", sync=True)
            self.assertEqual(retry["status"], "completed")

    def test_per_project_lock_blocks_overlap_and_enqueue_error_releases_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            factory = self._build_factory(tmp)
            vid = self._create_single(factory)

            lock = factory._get_lock(vid)
            lock.acquire()
            try:
                for fn in (
                    lambda: factory.enqueue_run(vid, from_step="script", sync=True),
                    lambda: factory.update_script(vid, _script_payload()),
                    lambda: factory.review_project(vid, "rework", "Hoang", "Wait"),
                    lambda: factory.delete_project(vid),
                ):
                    with self.assertRaises(FactoryError) as err:
                        fn()
                    self.assertEqual(err.exception.status_code, 409)
            finally:
                lock.release()

            # Simulate failure between lock acquire and thread start in enqueue_run
            with mock.patch.object(factory.db, "next_id", side_effect=RuntimeError("db down")):
                with self.assertRaises(RuntimeError):
                    factory.enqueue_run(vid, from_step="script", sync=False)
            self.assertTrue(lock.acquire(blocking=False))
            lock.release()

    def test_concurrent_create_batch_and_enqueue_serialize_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            factory = self._build_factory(tmp)
            errors: list[Exception] = []
            batch_ids: list[str] = []
            project_ids: list[str] = []
            guard = threading.Lock()

            def worker() -> None:
                try:
                    batch = factory.create_batch(
                        {
                            "prompt": "1 video song song",
                            "render_mode": "card",
                            "palette": "cream",
                            "voice": "silent",
                            "ai_provider": "mock",
                            "max_videos": 1,
                        }
                    )
                    with guard:
                        batch_ids.append(batch["batch_id"])
                        project_ids.extend(batch["project_ids"])
                except Exception as exc:  # pragma: no cover - assertion checks empty
                    with guard:
                        errors.append(exc)

            threads = [threading.Thread(target=worker) for _ in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10)

            self.assertEqual(errors, [])
            self.assertEqual(len(batch_ids), 8)
            self.assertEqual(len(set(batch_ids)), 8)
            self.assertEqual(len(project_ids), 8)
            self.assertEqual(len(set(project_ids)), 8)

            # Concurrent enqueue_run across distinct projects must produce distinct JOB IDs
            job_ids: list[str] = []
            job_threads: list[threading.Thread] = []

            def run_job(pid: str) -> None:
                try:
                    job = factory.enqueue_run(pid, from_step="script", sync=True)
                    with guard:
                        job_ids.append(job["id"])
                except Exception as exc:  # pragma: no cover
                    with guard:
                        errors.append(exc)

            with mock.patch("app.video_factory.synthesize_voice", side_effect=_fake_voice):
                with mock.patch("app.video_factory.render_video", side_effect=_fake_render):
                    with mock.patch("app.video_factory.run_qc", side_effect=_fake_qc):
                        for pid in project_ids:
                            t = threading.Thread(target=run_job, args=(pid,))
                            job_threads.append(t)
                            t.start()
                        for t in job_threads:
                            t.join(timeout=10)

            self.assertEqual(errors, [])
            self.assertEqual(len(job_ids), 8)
            self.assertEqual(len(set(job_ids)), 8)

    def test_delete_project_and_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            factory = self._build_factory(tmp)
            vid = self._create_single(factory)
            summary = factory.state_summary()
            self.assertEqual(summary["total_projects"], 1)
            self.assertEqual(summary["status_counts"]["queued"], 1)
            self.assertEqual(len(factory.list_batches()), 1)

            deleted = factory.delete_project(vid)
            self.assertEqual(deleted, {"deleted": True, "project_id": vid})
            self.assertFalse((Path(tmp) / "projects" / vid).exists())
            with self.assertRaises(FactoryError) as err:
                factory.get_project(vid)
            self.assertEqual(err.exception.status_code, 404)

    def test_stale_disk_artifacts_blocked_on_qc_after_script_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            factory = self._build_factory(tmp)
            vid = self._create_single(factory)

            with mock.patch("app.video_factory.synthesize_voice", side_effect=_fake_voice):
                with mock.patch("app.video_factory.render_video", side_effect=_fake_render):
                    with mock.patch("app.video_factory.run_qc", side_effect=_fake_qc):
                        first_job = factory.enqueue_run(vid, from_step="script", sync=True)
            self.assertEqual(first_job["status"], "completed")

            pdir = Path(tmp) / "projects" / vid
            self.assertTrue((pdir / "audio" / "voice_meta.json").is_file())
            self.assertTrue((pdir / "video.mp4").is_file())

            edited_once = factory.update_script(vid, _script_payload(), actor="Hoang")
            self.assertEqual(edited_once["status"], "rework")
            # Editing again must preserve 'rework' instead of reverting to 'queued'
            edited_twice = factory.update_script(vid, _script_payload(), actor="Hoang")
            self.assertEqual(edited_twice["status"], "rework")

            with mock.patch("app.video_factory.run_qc", side_effect=_fake_qc) as qc_mock:
                stale_job = factory.enqueue_run(vid, from_step="qc", sync=True)
            qc_mock.assert_not_called()
            self.assertEqual(stale_job["status"], "failed")
            proj = factory.get_project(vid)
            self.assertEqual(proj["status"], "failed")
            self.assertIsNone(proj["qc_passed"])

    def test_mkdir_error_releases_lock_and_marks_failed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            factory = self._build_factory(tmp)
            vid = self._create_single(factory)

            with mock.patch.object(Path, "mkdir", side_effect=OSError("disk full")):
                failed_job = factory.enqueue_run(vid, from_step="script", sync=True)

            self.assertEqual(failed_job["status"], "failed")
            self.assertIn("disk full", failed_job["error_message"])
            self.assertEqual(factory.get_project(vid)["status"], "failed")

            with mock.patch("app.video_factory.synthesize_voice", side_effect=_fake_voice):
                with mock.patch("app.video_factory.render_video", side_effect=_fake_render):
                    with mock.patch("app.video_factory.run_qc", side_effect=_fake_qc):
                        retry = factory.enqueue_run(vid, from_step="script", sync=True)
            self.assertEqual(retry["status"], "completed")

    def test_max_videos_strict_integer_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            factory = self._build_factory(tmp)
            for bad_val in (True, False, 2.9, "2.9", "+2", "1_0", "-1", "0", "6", "٢"):
                with self.subTest(max_videos=bad_val):
                    with self.assertRaises(FactoryError) as err:
                        factory.create_batch(
                            {
                                "prompt": "1 video",
                                "ai_provider": "mock",
                                "max_videos": bad_val,
                            }
                        )
                    self.assertEqual(err.exception.status_code, 400)

            for good_val in (1, "1", None, ""):
                with self.subTest(max_videos=good_val):
                    res = factory.create_batch(
                        {
                            "prompt": "1 video",
                            "ai_provider": "mock",
                            "max_videos": good_val,
                        }
                    )
                    self.assertGreaterEqual(len(res["project_ids"]), 1)

    def test_approve_rejected_after_rework_even_with_stale_qc_passed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            factory = self._build_factory(tmp)
            vid = self._create_single(factory)
            with mock.patch("app.video_factory.synthesize_voice", side_effect=_fake_voice):
                with mock.patch("app.video_factory.render_video", side_effect=_fake_render):
                    with mock.patch("app.video_factory.run_qc", side_effect=_fake_qc):
                        job = factory.enqueue_run(vid, from_step="script", sync=True)
            self.assertEqual(job["status"], "completed")

            reworked = factory.review_project(vid, "rework", "Hoang", "Cần sửa nội dung")
            self.assertEqual(reworked["status"], "rework")
            self.assertTrue(reworked["qc_passed"])

            with self.assertRaises(FactoryError) as err:
                factory.review_project(vid, "approve", "Hoang", "Cố duyệt lại")
            self.assertEqual(err.exception.status_code, 409)

    def test_factory_forwards_env_binary_overrides_to_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bins = {}
            for name in ("ffmpeg", "ffprobe", "edge-tts"):
                path = root / f"fake_{name}"
                path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                path.chmod(0o755)
                bins[name] = str(path)

            factory = VideoFactory(
                db_path=root / "video_factory.db",
                projects_dir=root / "projects",
                provider_factory=_make_provider,
                cairo_checker=lambda: False,
                env={
                    "FFMPEG_BIN": bins["ffmpeg"],
                    "FFPROBE_BIN": bins["ffprobe"],
                    "EDGE_TTS_BIN": bins["edge-tts"],
                },
            )
            vid = self._create_single(factory)
            with mock.patch("app.video_factory.synthesize_voice", side_effect=_fake_voice) as voice_mock:
                with mock.patch("app.video_factory.render_video", side_effect=_fake_render) as render_mock:
                    with mock.patch("app.video_factory.run_qc", side_effect=_fake_qc) as qc_mock:
                        job = factory.enqueue_run(vid, from_step="script", sync=True)

            self.assertEqual(job["status"], "completed")
            self.assertEqual(voice_mock.call_args.kwargs["ffmpeg_bin"], bins["ffmpeg"])
            self.assertEqual(voice_mock.call_args.kwargs["ffprobe_bin"], bins["ffprobe"])
            self.assertEqual(voice_mock.call_args.kwargs["edge_tts_bin"], bins["edge-tts"])
            self.assertEqual(render_mock.call_args.kwargs["ffmpeg_bin"], bins["ffmpeg"])
            self.assertEqual(qc_mock.call_args.kwargs["ffprobe_bin"], bins["ffprobe"])


if __name__ == "__main__":
    unittest.main()
