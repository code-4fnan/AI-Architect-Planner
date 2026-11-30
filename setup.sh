#!/usr/bin/env bash
# AI House Planner - one-time setup (macOS / Linux). Needs Python 3.11+ and Node.js 20+.
set -euo pipefail
cd "$(dirname "$0")"

command -v python3 >/dev/null || { echo "Python 3.11+ is required: https://www.python.org/downloads/"; exit 1; }
command -v npm >/dev/null || { echo "Node.js 20+ is required: https://nodejs.org/"; exit 1; }

echo "[1/3] Setting up the Python backend..."
[ -d backend/.venv ] || python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install --upgrade pip
backend/.venv/bin/python -m pip install -r backend/requirements.txt
mkdir -p backend/data

echo "[2/3] Optional: the layout model (PyTorch, about 200 MB). The app works without it."
read -r -p "Install it now? [y/N] " yn
if [[ "${yn:-n}" =~ ^[Yy] ]]; then
  backend/.venv/bin/python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
fi

echo "[3/3] Installing the web frontend..."
(cd frontend && npm install)

echo "Setup complete. Run ./start.sh to start the app."
