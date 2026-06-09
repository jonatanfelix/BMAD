# Quick Fix: Backend Connection Error

## Masalah
```
Failed to connect to 'ws://localhost:5000/socket.io/'
ERR_CONNECTION_REFUSED
```

## Penyebab
Backend Flask tidak jalan di port 5000

---

## Solusi (Pilih salah satu)

### 1. Auto-Fix (RECOMMENDED)
```bash
cd D:\BMAD
fix_backend.bat
```
Script ini akan:
- Check backend status
- Check dependencies
- Kill port conflicts
- Start backend
- Verify connection

### 2. Quick Start Backend
```bash
cd D:\BMAD
start_backend_only.bat
```
Simple script untuk start backend saja.

### 3. Manual Start
```bash
cd D:\BMAD\ui
python app.py
```

### 4. Restart Semua
```bash
cd D:\BMAD
restart_bmad.bat
```
Restart semua komponen (backend, worker, telegram, frontend).

---

## Verifikasi

### Check backend running:
```bash
netstat -ano | findstr ":5000" | findstr "LISTENING"
```
Jika ada output → Backend jalan ✓

### Test API:
```bash
curl http://localhost:5000/api/status
```
atau buka browser: http://localhost:5000/api/status

### Frontend:
Buka: http://localhost:5173
- Check console (F12) untuk errors
- Look for "Connected" indicator

---

## Troubleshooting

### Error: Missing packages
```bash
pip install flask flask-socketio flask-cors python-socketio
```

### Error: Port 5000 in use
```bash
# See what's using it:
netstat -ano | findstr ":5000"

# Kill (replace PID):
taskkill /F /PID <PID>
```

### Error: Config file
Check: `config/app_config.yaml` exists

---

## Files Created

1. **fix_backend.bat** - Full diagnostic + auto-fix
2. **start_backend_only.bat** - Simple backend starter
3. **DEBUG_BACKEND_CONNECTION.md** - Detailed analysis

---

## Next Steps

1. Run `fix_backend.bat` atau `start_backend_only.bat`
2. Wait 5 seconds
3. Open http://localhost:5173
4. Should see dashboard without errors
