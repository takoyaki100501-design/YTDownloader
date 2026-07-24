#!/usr/bin/env bash
# YTDownloader Pro v5.0 - development run
cd "$(dirname "$0")"
source venv/bin/activate 2>/dev/null || true
export PORT="${PORT:-5000}"
export HOST="${HOST:-0.0.0.0}"
python3 app.py
