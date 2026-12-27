from __future__ import annotations

import json
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from app.ai_provider import AIProviderError, MockAIProvider
from app.server import create_server
from app.video_factory import VideoFactory


def _mock_factory(tmp: str, *, env: dict[str, str] | None = None) -> VideoFactory:
    root = Path(tmp)
    return VideoFactory(
        db_path=root / "vf.db",
        projects_dir=root / "projects",
        provider_factory=lambda _: MockAIProvider(
            responses=[
                {
                    "videos": [
                        {"title": "Video Demo", "topic": "Demo", "audience": "Dev", "goal": "Test"}
                    ]
                }
            ]
        ),
        cairo_checker=lambda: False,
        env={} if env is None else env,
    )


def _send_raw_http(port: int, raw: bytes) -> tuple[int, str]:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(raw)
        sock.shutdown(socket.SHUT_WR)
        chunks: list[bytes] = []
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
    text = b"".join(chunks).decode("utf-8", errors="replace")
    status_line = text.splitlines()[0] if text else ""
    parts = status_line.split()
    code = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
    return code, text


class TestServer(unittest.TestCase):
    def _start_server(self, factory: VideoFactory) -> tuple[object, str, int]:
        server = create_server("127.0.0.1", 0, factory)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, f"http://127.0.0.1:{port}", port

    def test_rest_api_range_streaming_and_traversal_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            factory = _mock_factory(tmp)
            server, base, _ = self._start_server(factory)
            try:
                # 1. Health endpoint
                with urllib.request.urlopen(f"{base}/api/health") as resp:
                    self.assertEqual(resp.status, 200)
                    health = json.loads(resp.read().decode("utf-8"))
                    self.assertIn("tools", health)

                # 2. UI index page
                with urllib.request.urlopen(f"{base}/") as resp:
                    self.assertEqual(resp.status, 200)
                    html = resp.read().decode("utf-8")
                    self.assertIn("Mini Video Factory", html)

                # 3. Create batch
                req = urllib.request.Request(
                    f"{base}/api/batches",
                    data=json.dumps(
                        {
                            "prompt": "1 video demo",
                            "render_mode": "card",
                            "palette": "cream",
                            "voice": "silent",
                            "ai_provider": "mock",
                            "max_videos": 1,
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req) as resp:
                    self.assertEqual(resp.status, 201)
                    created = json.loads(resp.read().decode("utf-8"))
                vid = created["project_ids"][0]

                # 4. Write a dummy MP4 and verify full GET + HTTP Range 206 / 416 cases
                mp4_path = Path(tmp) / "projects" / vid / "video.mp4"
                mp4_path.write_bytes(b"0123456789ABCDEF")
                with urllib.request.urlopen(f"{base}/files/{vid}/video.mp4") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.headers.get("Accept-Ranges"), "bytes")
                    self.assertEqual(resp.read(), b"0123456789ABCDEF")

                range_cases = [
                    ("bytes=2-5", b"2345", "bytes 2-5/16"),
                    ("bytes=2-", b"23456789ABCDEF", "bytes 2-15/16"),
                    ("bytes=-4", b"CDEF", "bytes 12-15/16"),
                    ("bytes=-100", b"0123456789ABCDEF", "bytes 0-15/16"),
                ]
                for header, expected_body, expected_content_range in range_cases:
                    range_req = urllib.request.Request(
                        f"{base}/files/{vid}/video.mp4",
                        headers={"Range": header},
                    )
                    with urllib.request.urlopen(range_req) as resp:
                        self.assertEqual(resp.status, 206, header)
                        self.assertEqual(resp.read(), expected_body, header)
                        self.assertEqual(resp.headers.get("Content-Range"), expected_content_range, header)

                for bad_range in ("bytes=16-20", "bytes=5-2", "bytes=-0", "bytes=-", "items=0-5"):
                    bad_req = urllib.request.Request(
                        f"{base}/files/{vid}/video.mp4",
                        headers={"Range": bad_range},
                    )
                    with self.assertRaises(urllib.error.HTTPError, msg=bad_range) as ctx:
                        urllib.request.urlopen(bad_req)
                    self.assertEqual(ctx.exception.code, 416, bad_range)
                    self.assertEqual(ctx.exception.headers.get("Content-Range"), "bytes */16", bad_range)

                empty_path = Path(tmp) / "projects" / vid / "empty.bin"
                empty_path.write_bytes(b"")
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(
                        urllib.request.Request(
                            f"{base}/files/{vid}/empty.bin",
                            headers={"Range": "bytes=0-0"},
                        )
                    )
                self.assertEqual(ctx.exception.code, 416)
                self.assertEqual(ctx.exception.headers.get("Content-Range"), "bytes */0")

                # 5. Traversal blocked with 403
                for traversal_url in (
                    f"{base}/files/{vid}/..%2F..%2Fetc%2Fpasswd",
                    f"{base}/files/{vid}/%2e%2e/etc/passwd",
                    f"{base}/files/bad..id/video.mp4",
                ):
                    with self.assertRaises(urllib.error.HTTPError, msg=traversal_url) as ctx:
                        urllib.request.urlopen(traversal_url)
                    self.assertEqual(ctx.exception.code, 403, traversal_url)
            finally:
                server.shutdown()
                server.server_close()

    def test_remaining_endpoints_validation_and_secret_scrubbing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            secret = "AIzaSySecretKeyValue123456"
            factory = _mock_factory(tmp, env={"GEMINI_API_KEY": secret})
            server, base, port = self._start_server(factory)
            try:
                # Secret never exposed via health
                with urllib.request.urlopen(f"{base}/api/health") as resp:
                    self.assertNotIn(secret, resp.read().decode("utf-8"))

                # Invalid limit / offset return 400
                for qs in ("limit=abc", "offset=xyz", "limit=0", "offset=-1", "limit=+5", "limit=1_0", "offset=+1", "offset=1_0"):
                    with self.assertRaises(urllib.error.HTTPError, msg=qs) as ctx:
                        urllib.request.urlopen(f"{base}/api/projects?{qs}")
                    self.assertEqual(ctx.exception.code, 400, qs)

                # Invalid Content-Length headers return 400
                for bad_cl in ("abc", "-5", "+5", "1_0"):
                    raw = (
                        "POST /api/batches HTTP/1.1\r\n"
                        "Host: 127.0.0.1\r\n"
                        f"Content-Length: {bad_cl}\r\n"
                        "Content-Type: application/json\r\n"
                        "Connection: close\r\n\r\n"
                    ).encode("ascii")
                    code, _ = _send_raw_http(port, raw)
                    self.assertEqual(code, 400, bad_cl)

                # Invalid auto_run values return 400
                for bad_auto_run in ("true", "false", 1, 0, [], {}):
                    req = urllib.request.Request(
                        f"{base}/api/batches",
                        data=json.dumps(
                            {
                                "prompt": "1 video demo",
                                "ai_provider": "mock",
                                "max_videos": 1,
                                "auto_run": bad_auto_run,
                            }
                        ).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError, msg=repr(bad_auto_run)) as ctx:
                        urllib.request.urlopen(req)
                    self.assertEqual(ctx.exception.code, 400)

                # Invalid JSON and non-object JSON return 400
                for bad_body in (b"{not-json", b"[]"):
                    req = urllib.request.Request(
                        f"{base}/api/batches",
                        data=bad_body,
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(req)
                    self.assertEqual(ctx.exception.code, 400)

                # Create batch, inspect list/detail
                create_req = urllib.request.Request(
                    f"{base}/api/batches",
                    data=json.dumps({"prompt": "1 video demo", "ai_provider": "mock", "max_videos": 1}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(create_req) as resp:
                    vid = json.loads(resp.read().decode("utf-8"))["project_ids"][0]

                with urllib.request.urlopen(f"{base}/api/batches") as resp:
                    self.assertEqual(len(json.loads(resp.read().decode("utf-8"))["batches"]), 1)
                with urllib.request.urlopen(f"{base}/api/projects") as resp:
                    self.assertEqual(len(json.loads(resp.read().decode("utf-8"))["projects"]), 1)
                with urllib.request.urlopen(f"{base}/api/projects/{vid}") as resp:
                    self.assertEqual(json.loads(resp.read().decode("utf-8"))["id"], vid)

                # PUT script validation + update
                bad_script_req = urllib.request.Request(
                    f"{base}/api/projects/{vid}/script",
                    data=json.dumps({"title": ""}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="PUT",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_script_req)
                self.assertEqual(ctx.exception.code, 400)

                scene_text = "Đây là nội dung lời đọc mẫu ngắn gọn để kiểm thử kịch bản video."
                valid_script = {
                    "hook": "Xin chào các bạn đến với bản demo hôm nay!",
                    "scenes": [
                        {
                            "index": idx,
                            "title": f"CẢNH {idx}",
                            "text": f"{scene_text} Phần thứ {idx}.",
                            "caption": f"Tóm tắt cảnh {idx}",
                        }
                        for idx in range(1, 6)
                    ],
                }
                put_req = urllib.request.Request(
                    f"{base}/api/projects/{vid}/script",
                    data=json.dumps(valid_script).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="PUT",
                )
                with urllib.request.urlopen(put_req) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(
                        json.loads(resp.read().decode("utf-8"))["script"]["hook"],
                        valid_script["hook"],
                    )

                # POST run -> 202 and GET job -> 200
                run_req = urllib.request.Request(
                    f"{base}/api/projects/{vid}/run",
                    data=json.dumps({"from_step": "script"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(run_req) as resp:
                    self.assertEqual(resp.status, 202)
                    job_id = json.loads(resp.read().decode("utf-8"))["id"]

                deadline = time.time() + 5
                while time.time() < deadline:
                    with urllib.request.urlopen(f"{base}/api/jobs/{job_id}") as resp:
                        job = json.loads(resp.read().decode("utf-8"))
                    if job["status"] != "running":
                        break
                    time.sleep(0.05)
                self.assertNotEqual(job["status"], "running")

                # Review gate: approve blocked before QC pass (409), rework allowed (200)
                approve_req = urllib.request.Request(
                    f"{base}/api/projects/{vid}/review",
                    data=json.dumps({"decision": "approve", "reviewer": "An", "note": "Thử duyệt"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(approve_req)
                self.assertEqual(ctx.exception.code, 409)

                rework_req = urllib.request.Request(
                    f"{base}/api/projects/{vid}/review",
                    data=json.dumps({"decision": "rework", "reviewer": "An", "note": "Cần sửa"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(rework_req) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(json.loads(resp.read().decode("utf-8"))["status"], "rework")

                # Delete project -> 200, then GET -> 404
                del_req = urllib.request.Request(f"{base}/api/projects/{vid}", method="DELETE")
                with urllib.request.urlopen(del_req) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertTrue(json.loads(resp.read().decode("utf-8"))["deleted"])
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/api/projects/{vid}")
                self.assertEqual(ctx.exception.code, 404)
            finally:
                server.shutdown()
                server.server_close()

    def test_error_responses_scrub_secrets_and_ui_avoids_inline_dynamic_handlers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_secret = "sk-1234567890abcdef"

            def _failing_provider(_: str) -> MockAIProvider:
                raise AIProviderError(f"API failed with {raw_secret}", code="provider_error")

            factory = VideoFactory(
                db_path=root / "vf.db",
                projects_dir=root / "projects",
                provider_factory=_failing_provider,
                cairo_checker=lambda: False,
                env={},
            )
            server, base, _ = self._start_server(factory)
            try:
                req = urllib.request.Request(
                    f"{base}/api/batches",
                    data=json.dumps({"prompt": "1 video demo", "ai_provider": "mock"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req)
                self.assertEqual(ctx.exception.code, 502)
                body = ctx.exception.read().decode("utf-8")
                self.assertNotIn(raw_secret, body)
                self.assertIn("[REDACTED]", body)

                # Verify _send_json itself redacts sensitive keys
                orig_health = factory.health
                factory.health = lambda: {"api_key": "super-secret-value", "tools": {}}  # type: ignore[method-assign]
                try:
                    with urllib.request.urlopen(f"{base}/api/health") as resp:
                        health_body = resp.read().decode("utf-8")
                    self.assertNotIn("super-secret-value", health_body)
                    self.assertIn("[REDACTED]", health_body)
                finally:
                    factory.health = orig_health  # type: ignore[method-assign]

                with urllib.request.urlopen(f"{base}/") as resp:
                    html = resp.read().decode("utf-8")
                self.assertNotIn("onclick=\"openReview(", html)
                self.assertNotIn("onclick=\"submitReview(", html)
                self.assertNotIn("poster=\"${poster}\"", html)
                self.assertIn("data-action=", html)
                self.assertIn("STEPS[Math.min((job.completed_steps || []).length, STEPS.length - 1)]", html)
                self.assertIn("clearTimeout(pollTimer);", html)

                # Unexpected exception returns scrubbed JSON 500
                orig_health = factory.health

                def _boom() -> dict[str, object]:
                    raise RuntimeError("kaboom sk-1234567890abcdef")

                factory.health = _boom  # type: ignore[method-assign]
                try:
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(f"{base}/api/health")
                    self.assertEqual(ctx.exception.code, 500)
                    err_body = ctx.exception.read().decode("utf-8")
                    self.assertNotIn("sk-1234567890abcdef", err_body)
                    self.assertIn("[REDACTED]", err_body)
                    self.assertIn("Lỗi máy chủ nội bộ:", json.loads(err_body)["error"])
                finally:
                    factory.health = orig_health  # type: ignore[method-assign]
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
