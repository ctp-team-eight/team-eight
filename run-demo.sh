#!/usr/bin/env bash
# Starts the whole MedAid demo locally: builds the data, then runs the backend and the website.
#   ./run-demo.sh            reuse the existing setup
#   ./run-demo.sh --setup    (re)install everything first: engine, backend and frontend
# Stop with Ctrl+C.
set -euo pipefail
cd "$(dirname "$0")"

if [[ "${1:-}" == "--setup" || ! -d backend/.venv || ! -d frontend/node_modules ]]; then
  echo "==> Installing the backend and the C++ engine (takes a minute the first time)"
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install -q --upgrade pip
  # Run from backend/, because pip resolves "-e ../engine" against the current folder.
  (cd backend && .venv/bin/pip install -q -r requirements.txt)
  echo "==> Installing the frontend"
  (cd frontend && npm install --no-audit --no-fund)
fi

echo "==> Preparing the synthetic demo database"
backend/.venv/bin/python database/seeds/seed_demo.py

echo "==> Starting the backend on http://localhost:8000 (API docs at /docs)"
(cd backend && .venv/bin/uvicorn app.main:app --port 8000) &
BACKEND=$!
trap 'kill $BACKEND 2>/dev/null' EXIT

echo "==> Starting the website on http://localhost:5173"
echo "    Log in with maria@medaid.test / demo1234"
cd frontend && npx vite --port 5173
