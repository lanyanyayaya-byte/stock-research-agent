#!/usr/bin/env bash
set -e

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "Starting Signal Stock Research Backend on http://127.0.0.1:8000 ..."
(
  cd "$ROOT_DIR/backend"
  .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
) &
BE_PID=$!

echo "Starting Signal Stock Research Frontend on http://127.0.0.1:5173 ..."
(
  cd "$ROOT_DIR/frontend"
  npm run dev -- --host 127.0.0.1 --port 5173
) &
FE_PID=$!

trap "kill $BE_PID $FE_PID 2>/dev/null || true" EXIT INT TERM
wait
