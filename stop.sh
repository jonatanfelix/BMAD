#!/usr/bin/env bash
echo "============================================"
echo "   STOPPING BMAD"
echo "============================================"

echo "[1/2] Stopping all BMAD Python processes..."
pkill -f "python.*runner.py" 2>/dev/null && echo "  ✓ Worker stopped" || echo "  - Worker not running"
pkill -f "python.*app.py" 2>/dev/null && echo "  ✓ Backend stopped" || echo "  - Backend not running"
pkill -f "python.*telegram_service.py" 2>/dev/null && echo "  ✓ Telegram bot stopped" || echo "  - Telegram bot not running"

echo ""
echo "[2/2] Verifying..."
sleep 1
if pgrep -f "python.*(runner|app|telegram_service)\.py" > /dev/null; then
    echo "  ⚠ Some processes still running. Force kill..."
    pkill -9 -f "python.*(runner|app|telegram_service)\.py" 2>/dev/null || true
    echo "  ✓ Force stopped"
else
    echo "  ✓ All processes stopped"
fi

echo ""
echo "============================================"
echo "   BMAD STOPPED!"
echo "============================================"
