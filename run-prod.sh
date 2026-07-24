#!/usr/bin/env bash
# YTDownloader Pro v5.0 - production run (Gunicorn, HTTP only; put Nginx/Cloudflare in front for HTTPS)
cd "$(dirname "$0")"
source venv/bin/activate 2>/dev/null || true
export PORT="${PORT:-5000}"
export HOST="${HOST:-0.0.0.0}"

exec gunicorn \
  --bind "${HOST}:${PORT}" \
  --workers 3 \
  --threads 4 \
  --timeout 3600 \
  wsgi:app
