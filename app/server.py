#!/usr/bin/env python3
"""AIM SDLC Factory — bảng Kanban SDLC thật, chạy bằng một lệnh.

    python3 app/server.py            # http://127.0.0.1:8765
    python3 app/server.py --port 9000

Chỉ thư viện chuẩn Python, không cần cài thêm, chạy ngoại tuyến.
"""

from __future__ import annotations

import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from factory import Factory, FactoryError

ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).resolve().parent / "static"
factory = Factory(ROOT / "data" / "factory.db")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass

    def _send_json(self, payload: object, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        data = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(data, dict):
            raise FactoryError("Nội dung gửi lên phải là một JSON object.")
        return data

    def do_GET(self) -> None:
        try:
            if self.path in ("/", "/index.html"):
                body = (STATIC / "index.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/api/state":
                self._send_json(factory.state())
            elif self.path == "/api/health":
                self._send_json({"ok": True})
            elif match := re.fullmatch(r"/api/requests/([\w-]+)/ac-prompt", self.path):
                self._send_json(factory.ac_prompt(match.group(1)))
            elif match := re.fullmatch(r"/api/requests/([\w-]+)", self.path):
                self._send_json(factory.get(match.group(1)))
            else:
                self._send_json({"error": "Không tìm thấy đường dẫn."}, 404)
        except FactoryError as exc:
            self._send_json({"error": str(exc), "errors": exc.errors}, 400)

    def do_POST(self) -> None:
        try:
            if self.path == "/api/requests":
                self._send_json(factory.create(self._read_json()), 201)
            elif self.path == "/api/reset":
                self._read_json()
                self._send_json(factory.reset())
            elif self.path == "/api/sample-data/delete":
                self._read_json()
                self._send_json(factory.delete_sample_data())
            elif match := re.fullmatch(r"/api/requests/([\w-]+)/move", self.path):
                data = self._read_json()
                self._send_json(
                    factory.move(match.group(1), str(data.get("station") or ""))
                )
            elif match := re.fullmatch(r"/api/requests/([\w-]+)/advance", self.path):
                self._read_json()
                self._send_json(factory.advance(match.group(1)))
            elif match := re.fullmatch(r"/api/requests/([\w-]+)/approve", self.path):
                data = self._read_json()
                self._send_json(
                    factory.approve(
                        match.group(1),
                        str(data.get("approver") or ""),
                        str(data.get("note") or ""),
                    )
                )
            elif match := re.fullmatch(r"/api/requests/([\w-]+)/reject", self.path):
                data = self._read_json()
                self._send_json(
                    factory.reject(
                        match.group(1),
                        str(data.get("approver") or ""),
                        str(data.get("note") or ""),
                    )
                )
            elif match := re.fullmatch(r"/api/requests/([\w-]+)/spec-draft", self.path):
                self._read_json()
                self._send_json(factory.spec_draft(match.group(1)))
            elif match := re.fullmatch(r"/api/requests/([\w-]+)/ac-json", self.path):
                self._send_json(factory.save_ac_json(match.group(1), self._read_json()))
            elif match := re.fullmatch(r"/api/requests/([\w-]+)/build", self.path):
                self._send_json(factory.record_build(match.group(1), self._read_json()))
            elif match := re.fullmatch(r"/api/requests/([\w-]+)/test-result", self.path):
                self._send_json(factory.record_test(match.group(1), self._read_json()))
            elif match := re.fullmatch(r"/api/requests/([\w-]+)/review", self.path):
                self._send_json(factory.record_review(match.group(1), self._read_json()))
            else:
                self._send_json({"error": "Không tìm thấy đường dẫn."}, 404)
        except FactoryError as exc:
            self._send_json({"error": str(exc), "errors": exc.errors}, 400)
        except json.JSONDecodeError as exc:
            self._send_json({"error": f"JSON không hợp lệ: {exc.msg}."}, 400)

    def do_PUT(self) -> None:
        try:
            if match := re.fullmatch(r"/api/requests/([\w-]+)", self.path):
                self._send_json(factory.update(match.group(1), self._read_json()))
            else:
                self._send_json({"error": "Không tìm thấy đường dẫn."}, 404)
        except FactoryError as exc:
            self._send_json({"error": str(exc), "errors": exc.errors}, 400)
        except json.JSONDecodeError as exc:
            self._send_json({"error": f"JSON không hợp lệ: {exc.msg}."}, 400)

    def do_DELETE(self) -> None:
        try:
            if match := re.fullmatch(r"/api/requests/([\w-]+)", self.path):
                factory.delete(match.group(1))
                self._send_json({"deleted": match.group(1)})
            else:
                self._send_json({"error": "Không tìm thấy đường dẫn."}, 404)
        except FactoryError as exc:
            self._send_json({"error": str(exc), "errors": exc.errors}, 400)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"AIM SDLC Factory đang chạy tại http://{args.host}:{args.port}")
    print("Nhấn Ctrl+C để dừng.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
