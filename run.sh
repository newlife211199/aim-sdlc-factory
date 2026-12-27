#!/bin/sh
# Chạy Mini Video Factory: ./run.sh [port] | ./run.sh doctor
set -e
cd "$(dirname "$0")"

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

PYTHON_BIN="${PYTHON_BIN:-}"
if [ -z "$PYTHON_BIN" ]; then
  if [ -x /opt/homebrew/bin/python3 ]; then
    PYTHON_BIN=/opt/homebrew/bin/python3
  else
    PYTHON_BIN=python3
  fi
fi

if [ "$1" = "doctor" ]; then
  exec "$PYTHON_BIN" -c "import json; from app.doctor import run_doctor; print(json.dumps(run_doctor(), ensure_ascii=False, indent=2))"
fi

exec "$PYTHON_BIN" app/server.py --port "${1:-${VIDEO_FACTORY_PORT:-8765}}"
