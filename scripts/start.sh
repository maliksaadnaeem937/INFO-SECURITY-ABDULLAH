#!/usr/bin/env bash
set -eu

/opt/venv/bin/python -m uvicorn main:app --app-dir /app/backend --host 127.0.0.1 --port 8000 &
backend_pid=$!
node /app/frontend/server.js &
frontend_pid=$!

trap 'kill "$backend_pid" "$frontend_pid" 2>/dev/null || true' EXIT
trap 'exit 0' INT TERM
wait -n "$backend_pid" "$frontend_pid"
