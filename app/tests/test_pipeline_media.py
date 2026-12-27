from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.doctor import find_binary, find_vietnamese_font
from app.pipeline.qc import run_qc
from app.pipeline.render import (
    _concat_quote_path,
    _ff_escape_path,
    _render_svg_segment,
    _run_ffmpeg,
    _strict_url_fetcher,
    render_video,
)
from app.pipeline.scenes import build_card_scenes
from app.pipeline.voice import (
    _create_silent_mp3,
    estimate_duration_s,
    probe_duration_s,
    synthesize_voice,
)


def _short_script() -> dict:
    return {
        "hook": "Test hook",
        "scenes": [
            {"index": 1, "title": "CẢNH MỘT", "text": "Xin chào thế giới video ngắn.", "caption": "Xin chào"},
            {"index": 2, "title": "CẢNH HAI", "text": "Đây là cảnh thứ hai kiểm thử.", "caption": "Cảnh hai"},
        ],
        "word_count": 13,
    }


class TestPipelineMedia(unittest.TestCase):
    def test_estimate_duration_s_minimum(self) -> None:
        self.assertGreaterEqual(estimate_duration_s("a"), 2.5)
        self.assertGreater(estimate_duration_s("từ " * 50), 10.0)

    def test_voice_fallback_to_silent_sample_when_edge_tts_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "audio"
            script = _short_script()

            def fake_run(cmd, **kwargs):
                if cmd[0].endswith("edge-tts"):
                    return subprocess.CompletedProcess(cmd, 1, "", "network error")
                if "anullsrc" in " ".join(cmd):
                    Path(cmd[-1]).write_bytes(b"X" * 2048)
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                return subprocess.CompletedProcess(cmd, 0, "2.5\n", "")

            with mock.patch("app.pipeline.voice.subprocess.run", side_effect=fake_run):
                meta = synthesize_voice(
                    script,
                    out_dir,
                    "vi-VN-NamMinhNeural",
                    ffmpeg_bin="/usr/bin/ffmpeg",
                    ffprobe_bin="/usr/bin/ffprobe",
                    edge_tts_bin="/usr/bin/edge-tts",
                )
            self.assertEqual(meta["voice_status"], "silent_sample")
            self.assertEqual(len(meta["segments"]), 2)
            self.assertTrue((out_dir / "voice_meta.json").is_file())

    def test_voice_silent_chosen_marks_explicit_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "audio"

            def fake_run(cmd, **kwargs):
                if "anullsrc" in " ".join(cmd):
                    Path(cmd[-1]).write_bytes(b"X" * 2048)
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                return subprocess.CompletedProcess(cmd, 0, "2.5\n", "")

            with mock.patch("app.pipeline.voice.subprocess.run", side_effect=fake_run):
                meta = synthesize_voice(
                    _short_script(),
                    out_dir,
                    "silent",
                    ffmpeg_bin="/usr/bin/ffmpeg",
                    ffprobe_bin="/usr/bin/ffprobe",
                )
            self.assertEqual(meta["voice_status"], "silent_chosen")

    @unittest.skipUnless(
        find_binary("ffmpeg") and find_binary("ffprobe") and find_vietnamese_font(),
        "Requires ffmpeg, ffprobe, and a Vietnamese-capable font",
    )
    def test_real_ffmpeg_end_to_end_render_and_qc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = Path(tmp)
            script = _short_script()
            scenes = build_card_scenes(script, "cream")
            voice_meta = synthesize_voice(script, project_dir / "audio", "silent")
            render_info = render_video(script, scenes, voice_meta, project_dir)
            self.assertTrue(Path(render_info["video_path"]).is_file())
            self.assertEqual(len(render_info["frames"]), 2)
            qc = run_qc(project_dir, script, voice_meta)
            self.assertTrue(qc["passed"], msg=json.dumps(qc, ensure_ascii=False))
            self.assertEqual(qc["width"], 1080)
            self.assertEqual(qc["height"], 1920)
            self.assertEqual(qc["video_codec"], "h264")
            self.assertEqual(qc["audio_codec"], "aac")
            self.assertTrue((project_dir / "qc.json").is_file())

    def test_escaping_and_secret_scrubbing_and_svg_url_fetcher(self) -> None:
        self.assertEqual(
            _concat_quote_path(Path("/tmp/a'b/seg_01.mp4")),
            "file '/tmp/a'\\''b/seg_01.mp4'",
        )
        self.assertEqual(
            _ff_escape_path(Path("/tmp/a'b:c.txt")),
            "/tmp/a'\\\\\\''b\\:c.txt",
        )
        with self.assertRaises(ValueError):
            _strict_url_fetcher("https://example.com/evil.png")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            fake_cairosvg = mock.MagicMock()
            with mock.patch.dict("sys.modules", {"cairosvg": fake_cairosvg}):
                with mock.patch("app.pipeline.render.subprocess.run") as mock_run:
                    # Secret straddles the -400 char stderr tail boundary so slice-before-scrub would leak the suffix.
                    stderr_payload = "err Bearer supersecret12345 " + ("x" * 384)
                    mock_run.return_value = subprocess.CompletedProcess(
                        ["ffmpeg"], 1, "", stderr_payload
                    )
                    with self.assertRaises(RuntimeError) as ctx:
                        _render_svg_segment(
                            ffmpeg="/usr/bin/ffmpeg",
                            scene={"index": 1, "svg": "<svg></svg>"},
                            audio_path=tmp_dir / "a.mp3",
                            duration_s=2.5,
                            out_mp4=tmp_dir / "out.mp4",
                            tmp_dir=tmp_dir,
                            timeout_s=30,
                        )
            self.assertNotIn("supersecret12345", str(ctx.exception))
            self.assertIn("[REDACTED]", str(ctx.exception))
            _, kwargs = fake_cairosvg.svg2png.call_args
            self.assertIs(kwargs["unsafe"], False)
            self.assertIs(kwargs["url_fetcher"], _strict_url_fetcher)

    def test_unknown_render_mode_raises_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                render_video(
                    _short_script(),
                    {"render_mode": "invalid_mode", "scenes": []},
                    {"segments": []},
                    Path(tmp),
                    ffmpeg_bin="/usr/bin/ffmpeg",
                )

    def test_subprocess_timeout_raises_clean_runtime_error_and_qc_records_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = Path(tmp)
            with mock.patch(
                "app.pipeline.render.subprocess.run",
                side_effect=subprocess.TimeoutExpired(["ffmpeg"], 12),
            ):
                with self.assertRaises(RuntimeError) as render_ctx:
                    _run_ffmpeg(["/usr/bin/ffmpeg", "-version"], timeout_s=12)
                self.assertIn("12s", str(render_ctx.exception))

            with mock.patch(
                "app.pipeline.voice.subprocess.run",
                side_effect=subprocess.TimeoutExpired(["ffprobe"], 30),
            ):
                with self.assertRaises(RuntimeError):
                    probe_duration_s(project_dir / "a.mp3", "/usr/bin/ffprobe")
                with self.assertRaises(RuntimeError):
                    _create_silent_mp3(project_dir / "a.mp3", 2.5, "/usr/bin/ffmpeg")

            (project_dir / "video.mp4").write_bytes(b"fake")
            (project_dir / "frames").mkdir()
            with mock.patch(
                "app.pipeline.qc.subprocess.run",
                side_effect=subprocess.TimeoutExpired(["ffprobe"], 30),
            ):
                qc = run_qc(
                    project_dir,
                    _short_script(),
                    {"voice_status": "silent"},
                    ffprobe_bin="/usr/bin/ffprobe",
                )
            self.assertFalse(qc["passed"])
            self.assertTrue(any("30s" in err for err in qc["errors"]))

    def test_malformed_ffprobe_output_and_edge_tts_flag_format(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = Path(tmp)
            with mock.patch(
                "app.pipeline.voice.subprocess.run",
                return_value=subprocess.CompletedProcess(["ffprobe"], 0, "not-a-number\n", ""),
            ):
                with self.assertRaises(RuntimeError):
                    probe_duration_s(project_dir / "a.mp3", "/usr/bin/ffprobe")

            (project_dir / "video.mp4").write_bytes(b"fake")
            (project_dir / "frames").mkdir()
            with mock.patch(
                "app.pipeline.qc.subprocess.run",
                return_value=subprocess.CompletedProcess(["ffprobe"], 0, "{bad json", ""),
            ):
                qc = run_qc(
                    project_dir,
                    _short_script(),
                    {"voice_status": "silent"},
                    ffprobe_bin="/usr/bin/ffprobe",
                )
            self.assertFalse(qc["passed"])
            self.assertTrue(any("không hợp lệ" in err for err in qc["errors"]))

            captured_cmds: list[list[str]] = []

            def fake_run(cmd, **kwargs):
                captured_cmds.append(list(cmd))
                self.assertEqual(kwargs.get("errors"), "replace")
                if cmd[0].endswith("edge-tts"):
                    Path(cmd[-1]).write_bytes(b"A" * 2048)
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                return subprocess.CompletedProcess(cmd, 0, "2.5\n", "")

            dash_script = {
                "hook": "Test",
                "scenes": [{"index": 1, "title": "T", "text": "- Leading dash text", "caption": "C"}],
            }
            with mock.patch("app.pipeline.voice.subprocess.run", side_effect=fake_run):
                meta = synthesize_voice(
                    dash_script,
                    project_dir / "audio",
                    "vi-VN-NamMinhNeural",
                    ffmpeg_bin="/usr/bin/ffmpeg",
                    ffprobe_bin="/usr/bin/ffprobe",
                    edge_tts_bin="/usr/bin/edge-tts",
                )
            self.assertEqual(meta["voice_status"], "edge_tts")
            edge_cmd = captured_cmds[0]
            self.assertIn("--voice=vi-VN-NamMinhNeural", edge_cmd)
            self.assertIn("--text=- Leading dash text", edge_cmd)


if __name__ == "__main__":
    unittest.main()
