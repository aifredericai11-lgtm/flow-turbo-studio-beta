#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
echo "[Flow Studio Kit] Setting up standalone environment..."

PYTHON_BIN="${PYTHON_BIN:-python3}"
if [ ! -d ".venv" ]; then
  "$PYTHON_BIN" -m venv .venv
fi

# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e . --no-deps

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

echo ""
echo "Running system doctor..."
python cli.py doctor

echo ""
echo "Installation complete!"
echo "  1. Launch Chrome:  .venv/bin/python cli.py chrome --port 9225"
echo "  2. Start Server:   .venv/bin/python cli.py server"
echo "  3. Run Tests:      .venv/bin/python -m pytest -q"
