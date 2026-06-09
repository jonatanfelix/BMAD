#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "============================================"
echo "   STARTING BMAD"
echo "============================================"

# Stop any existing BMAD processes
echo "[CLEANUP] Stopping existing BMAD processes..."
pkill -f "python.*runner.py" 2>/dev/null || true
pkill -f "python.*app.py" 2>/dev/null || true
pkill -f "python.*telegram_service.py" 2>/dev/null || true
sleep 1

# Activate venv if it exists
if [ -f "$SCRIPT_DIR/venv/bin/activate" ]; then
    source "$SCRIPT_DIR/venv/bin/activate"
fi

echo "[1/3] Starting Backend (Port 5000)..."
cd "$SCRIPT_DIR/ui" && python app.py &
sleep 2

echo "[2/3] Starting Worker..."
cd "$SCRIPT_DIR" && python runner.py &
sleep 1

echo "[3/3] Starting Telegram Bot..."
cd "$SCRIPT_DIR" && python modules/telegram_service.py &

echo ""
echo "============================================"
echo "   BMAD STARTED!"
echo "   Dashboard: http://localhost:5000"
echo "   To stop: ./stop.sh"
echo "============================================"
