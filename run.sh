#!/bin/sh
# Chạy AIM SDLC Factory: ./run.sh [port]
set -e
cd "$(dirname "$0")"
exec python3 app/server.py --port "${1:-8765}"
