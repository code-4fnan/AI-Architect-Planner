#!/usr/bin/env bash
# AI House Planner - start the app (macOS / Linux). Press Ctrl+C to stop both servers.
set -euo pipefail
cd "$(dirname "$0")"
[ -d backend/.venv ] && [ -d frontend/node_modules ] || { echo "Please run ./setup.sh first."; exit 1; }
mkdir -p backend/data

(cd backend && .venv/bin/python -m uvicorn app.main:app --port 8000) &
API=$!
(cd frontend && npm run dev) &
WEB=$!
trap 'kill $API $WEB 2>/dev/null' EXIT INT TERM

echo "Starting... open http://localhost:3000 in your browser (the first load can take up to a minute)."
( sleep 12; command -v xdg-open >/dev/null && xdg-open http://localhost:3000 || command -v open >/dev/null && open http://localhost:3000 ) >/dev/null 2>&1 &
wait
