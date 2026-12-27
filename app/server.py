#!/usr/bin/env python3
"""Stdlib ThreadingHTTPServer for Mini Video Factory REST API, Range MP4 streaming, and Web UI."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.secrets import scrub_secrets, scrub_text  # noqa: E402
from app.video_factory import FactoryError, VideoFactory  # noqa: E402

STATIC_INDEX = Path(__file__).resolve().parent / "static" / "index.html"
_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")
_ASCII_DIGITS_RE = re.compile(r"\d+", re.ASCII)
MAX_BODY_BYTES = 10 * 1024 * 1024


def _read_json_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    raw_length = handler.headers.get("Content-Length")
    if raw_length is None or raw_length.strip() == "":
        return {}
    length_str = raw_length.strip()
    if not _ASCII_DIGITS_RE.fullmatch(length_str):
        raise FactoryError("Header Content-Length không hợp lệ.", status_code=400)
    length = int(length_str)
    if length == 0:
        return {}
    if length > MAX_BODY_BYTES:
        raise FactoryError("Body JSON quá lớn (tối đa 10 MB).", status_code=413)
    raw = handler.rfile.read(length)
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise FactoryError("Body JSON không hợp lệ.", status_code=400) from exc
    if not isinstance(parsed, dict):
        raise FactoryError("Body phải là JSON object.", status_code=400)
    return parsed


def _parse_int_query(query: dict[str, list[str]], key: str, default: int, *, minimum: int) -> int:
    raw = query.get(key, [str(default)])[0]
    if not _ASCII_DIGITS_RE.fullmatch(raw):
        raise FactoryError(f"Tham số '{key}' phải là số nguyên.", status_code=400)
    value = int(raw)
    if value < minimum:
        raise FactoryError(f"Tham số '{key}' phải >= {minimum}.", status_code=400)
    return value


def _send_json(handler: BaseHTTPRequestHandler, status: int, payload: Any) -> None:
    body = json.dumps(scrub_secrets(payload), ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    try:
        handler.end_headers()
        handler.wfile.write(body)
    except (BrokenPipeError, ConnectionResetError):
        return


def _send_416(handler: BaseHTTPRequestHandler, size: int) -> None:
    handler.send_response(416)
    handler.send_header("Content-Range", f"bytes */{size}")
    handler.send_header("Content-Length", "0")
    handler.send_header("X-Content-Type-Options", "nosniff")
    try:
        handler.end_headers()
    except (BrokenPipeError, ConnectionResetError):
        return


def _send_file_with_range(handler: BaseHTTPRequestHandler, path: Path) -> None:
    size = path.stat().st_size
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    range_header = handler.headers.get("Range")
    if range_header:
        match = _RANGE_RE.match(range_header.strip())
        if size == 0 or not match:
            _send_416(handler, size)
            return
        start_s, end_s = match.groups()
        if not start_s and not end_s:
            _send_416(handler, size)
            return
        if not start_s:
            suffix = int(end_s)
            if suffix <= 0:
                _send_416(handler, size)
                return
            start = max(0, size - suffix)
            end = size - 1
        elif not end_s:
            start = int(start_s)
            end = size - 1
        else:
            start = int(start_s)
            end = int(end_s)
        if start >= size or end < start:
            _send_416(handler, size)
            return
        end = min(end, size - 1)
        length = end - start + 1
        handler.send_response(206)
        handler.send_header("Content-Type", ctype)
        handler.send_header("Accept-Ranges", "bytes")
        handler.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        handler.send_header("Content-Length", str(length))
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.end_headers()
        try:
            with path.open("rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(65536, remaining))
                    if not chunk:
                        break
                    handler.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            return
        return

    handler.send_response(200)
    handler.send_header("Content-Type", ctype)
    handler.send_header("Accept-Ranges", "bytes")
    handler.send_header("Content-Length", str(size))
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    try:
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                handler.wfile.write(chunk)
    except (BrokenPipeError, ConnectionResetError):
        return


def create_server(host: str, port: int, factory: VideoFactory) -> ThreadingHTTPServer:
    """Build a ThreadingHTTPServer bound to the given VideoFactory instance."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _handle_error(self, exc: FactoryError) -> None:
            _send_json(self, exc.status_code, {"error": str(exc)})

        def _dispatch(self, fn: Callable[[], None]) -> None:
            try:
                fn()
            except FactoryError as exc:
                self._handle_error(exc)
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception as exc:
                _send_json(self, 500, {"error": scrub_text(f"Lỗi máy chủ nội bộ: {exc}")})

        def do_GET(self) -> None:  # noqa: N802
            def _handle() -> None:
                parsed = urlparse(self.path)
                path = parsed.path
                query = parse_qs(parsed.query)
                if path in ("/", "/index.html"):
                    html = STATIC_INDEX.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(html)))
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    self.wfile.write(html)
                    return
                if path == "/api/health":
                    _send_json(self, 200, factory.health())
                    return
                if path == "/api/batches":
                    _send_json(self, 200, {"batches": factory.list_batches()})
                    return
                if path == "/api/projects":
                    limit = _parse_int_query(query, "limit", 50, minimum=1)
                    offset = _parse_int_query(query, "offset", 0, minimum=0)
                    items = factory.list_projects(
                        batch_id=query.get("batch_id", [None])[0],
                        status=query.get("status", [None])[0],
                        limit=limit,
                        offset=offset,
                    )
                    _send_json(self, 200, {"projects": items})
                    return
                m_proj = re.fullmatch(r"/api/projects/([^/]+)", path)
                if m_proj:
                    _send_json(self, 200, factory.get_project(unquote(m_proj.group(1))))
                    return
                m_job = re.fullmatch(r"/api/jobs/([^/]+)", path)
                if m_job:
                    _send_json(self, 200, factory.get_job(unquote(m_job.group(1))))
                    return
                m_file = re.fullmatch(r"/files/([^/]+)/(.+)", path)
                if m_file:
                    target = factory.resolve_project_file(
                        unquote(m_file.group(1)),
                        unquote(m_file.group(2)),
                    )
                    _send_file_with_range(self, target)
                    return
                _send_json(self, 404, {"error": "Không tìm thấy endpoint."})

            self._dispatch(_handle)

        def do_POST(self) -> None:  # noqa: N802
            def _handle() -> None:
                path = urlparse(self.path).path
                body = _read_json_body(self)
                if path == "/api/batches":
                    raw_auto_run = body.get("auto_run")
                    if raw_auto_run is None:
                        auto_run = False
                    elif isinstance(raw_auto_run, bool):
                        auto_run = raw_auto_run
                    else:
                        raise FactoryError("auto_run phải là boolean.", status_code=400)
                    res = factory.create_batch(body, auto_run=auto_run)
                    _send_json(self, 201, res)
                    return
                m_run = re.fullmatch(r"/api/projects/([^/]+)/run", path)
                if m_run:
                    job = factory.enqueue_run(
                        unquote(m_run.group(1)),
                        from_step=str(body.get("from_step") or "script"),
                    )
                    _send_json(self, 202, job)
                    return
                m_rev = re.fullmatch(r"/api/projects/([^/]+)/review", path)
                if m_rev:
                    updated = factory.review_project(
                        unquote(m_rev.group(1)),
                        decision=str(body.get("decision") or ""),
                        reviewer=str(body.get("reviewer") or ""),
                        note=str(body.get("note") or ""),
                    )
                    _send_json(self, 200, updated)
                    return
                _send_json(self, 404, {"error": "Không tìm thấy endpoint."})

            self._dispatch(_handle)

        def do_PUT(self) -> None:  # noqa: N802
            def _handle() -> None:
                path = urlparse(self.path).path
                body = _read_json_body(self)
                m_script = re.fullmatch(r"/api/projects/([^/]+)/script", path)
                if m_script:
                    updated = factory.update_script(unquote(m_script.group(1)), body)
                    _send_json(self, 200, updated)
                    return
                _send_json(self, 404, {"error": "Không tìm thấy endpoint."})

            self._dispatch(_handle)

        def do_DELETE(self) -> None:  # noqa: N802
            def _handle() -> None:
                path = urlparse(self.path).path
                m_proj = re.fullmatch(r"/api/projects/([^/]+)", path)
                if m_proj:
                    _send_json(self, 200, factory.delete_project(unquote(m_proj.group(1))))
                    return
                _send_json(self, 404, {"error": "Không tìm thấy endpoint."})

            self._dispatch(_handle)

    return ThreadingHTTPServer((host, port), Handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mini Video Factory HTTP server")
    parser.add_argument("--host", default=os.environ.get("VIDEO_FACTORY_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("VIDEO_FACTORY_PORT", "8765")))
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("VIDEO_FACTORY_DATA_DIR", str(REPO_ROOT / "data")),
    )
    args = parser.parse_args(argv)
    data_dir = Path(args.data_dir)
    factory = VideoFactory(
        db_path=data_dir / "video_factory.db",
        projects_dir=data_dir / "projects",
    )
    server = create_server(args.host, args.port, factory)
    print(f"Mini Video Factory running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
