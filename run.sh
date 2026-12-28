#!/bin/sh
# Chạy Video Factory Studio đầy đủ (từ video-tool-factory):
#   ./run.sh [port]       -> chạy full Studio (mặc định 8090)
#   ./run.sh doctor       -> kiểm tra môi trường
#   ./run.sh mini [port]  -> chạy bản tối giản stdlib cũ (mặc định 8765)
set -e
cd "$(dirname "$0")"

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

if [ "$1" = "doctor" ]; then
  exec python3 -c "import json; from app.doctor import run_doctor; print(json.dumps(run_doctor(), ensure_ascii=False, indent=2))"
fi

if [ "$1" = "mini" ]; then
  shift
  exec python3 app/server.py --port "${1:-${VIDEO_FACTORY_PORT:-8765}}"
fi

PORT="${1:-${PORT:-8090}}"
HOST="${HOST:-127.0.0.1}"

PY=""
for c in /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3 python3.13 python3.12 python3.11 python3.10 python3; do
  if [ -x "$c" ] || command -v "$c" >/dev/null 2>&1; then
    PY="$c"
    break
  fi
done

if [ ! -d .venv ]; then
  echo "Tạo .venv bằng $PY..."
  "$PY" -m venv .venv
fi
if ! .venv/bin/python -c "import fastapi, uvicorn, PIL, numpy, cv2, cairosvg, edge_tts" >/dev/null 2>&1; then
  echo "Cài thư viện vào .venv..."
  .venv/bin/pip install -q -r requirements.txt
fi

echo "Video Factory Studio running at http://$HOST:$PORT"
exec .venv/bin/uvicorn backend.app:app --host "$HOST" --port "$PORT"
