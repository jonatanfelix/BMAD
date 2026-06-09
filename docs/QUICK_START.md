# 🚀 BMAD Quick Start Guide

## ✅ Working Scripts (TESTED)

### 1. **start_all.bat** - Start Everything
```bash
cd D:\BMAD
start_all.bat
```

**What it does:**
- ✅ Backend (Dashboard API - Port 5000)
- ✅ Worker (Process video jobs)
- ✅ Telegram (Approval + YouTube Upload)
- ✅ Frontend (React UI - Port 5173)
- ✅ Auto-opens browser to http://localhost:5173

**Wait 10 seconds** for all services to initialize.

---

### 2. **start_core_simple.bat** - Worker + Telegram Only
```bash
cd D:\BMAD
start_core_simple.bat
```

**What it does:**
- ✅ Worker (Process video jobs)
- ✅ Telegram (Approval + YouTube Upload)
- ❌ No dashboard

**Use when:** You don't need the UI dashboard.

---

### 3. **start_backend_only.bat** - Dashboard Only
```bash
cd D:\BMAD
start_backend_only.bat
```

**What it does:**
- ✅ Backend (Port 5000)
- ❌ No worker (jobs won't process)

**Use when:** You only want to view status.

---

### 4. **stop_all.bat** - Stop Everything
```bash
cd D:\BMAD
stop_all.bat
```

**What it does:**
- ❌ Stops all Python processes
- ❌ Stops all Node processes
- ❌ Clears ports 5000 and 5173

**Use when:** You want to stop all services cleanly.

---

## 📊 Service Windows

After running `start_all.bat`, you'll see **4 windows**:

### Window 1: BMAD Backend
```
🎬 BMAD Dashboard v3.1
Running on http://localhost:5000
```

### Window 2: BMAD Worker
```
!!! LOADED NEW RUNNER.PY V3.2 (IPC MODE) !!!
Queue Manager Initialized. Monitoring: runtime\queue.txt
Press Ctrl+C to stop.
```

### Window 3: BMAD Telegram
```
🤖 BMAD Bot Worker Online
This instance handles approvals & status.
Polling...
```

### Window 4: BMAD Frontend
```
VITE v4.x.x ready in xxx ms
➜ Local:   http://localhost:5173/
```

---

## 🎯 Common Use Cases

### Use Case 1: Full System (Process + Dashboard + Upload)
```bash
start_all.bat
```

**When:**
- ✅ Need to process new videos
- ✅ Need dashboard UI
- ✅ Need Telegram approval
- ✅ Need YouTube upload

---

### Use Case 2: Process Videos (No Dashboard)
```bash
start_core_simple.bat
```

**When:**
- ✅ Need to process videos
- ✅ Need Telegram approval/upload
- ❌ Don't need dashboard UI

---

### Use Case 3: Upload Existing Clips
```bash
# Just start Telegram
cd D:\BMAD
start "BMAD Telegram" cmd /k "python modules\telegram_service.py"
```

**When:**
- ✅ Already have processed clips
- ✅ Only need to approve + upload

---

### Use Case 4: View Status Only
```bash
start_backend_only.bat
```

**When:**
- ✅ Only want to view queue/history
- ❌ Don't need to process videos

---

## 🔧 Troubleshooting

### Issue: Port 5000 already in use

**Solution:**
```bash
stop_all.bat
# Wait 2 seconds
start_all.bat
```

### Issue: Service won't start

**Check:**
```bash
test_paths.bat
```

Should show all `[OK]`.

### Issue: Dashboard shows "Connection Refused"

**Fix:**
```bash
# Restart backend
stop_all.bat
start_backend_only.bat

# Wait 5 seconds, then refresh browser
```

---

## 📝 File Summary

| File | Purpose | Components |
|------|---------|------------|
| `start_all.bat` | Full system | Backend + Worker + Telegram + Frontend |
| `start_core_simple.bat` | Core services | Worker + Telegram |
| `start_backend_only.bat` | Dashboard only | Backend |
| `stop_all.bat` | Stop everything | Kills all services |
| `test_paths.bat` | Diagnostic | Check files + Python |

---

## ✅ Verification

After running `start_all.bat`:

### 1. Check Windows
- 4 command windows should be open
- No error messages

### 2. Check Ports
```bash
netstat -ano | findstr ":5000"  # Backend
netstat -ano | findstr ":5173"  # Frontend
```

Should show `LISTENING`.

### 3. Check Browser
Open: http://localhost:5173

Should show:
- ✅ Dashboard loads
- ✅ No connection errors
- ✅ Green "Connected" indicator

### 4. Check Telegram
Send message to bot: `/status`

Should reply:
```
🟢 System Online
📋 Queue: 0
🔥 Active Jobs: 0
```

---

## 🎉 Next Steps

### To Process a Video:
```bash
# Option 1: Via Dashboard
1. Open http://localhost:5173
2. Paste YouTube URL
3. Click Submit

# Option 2: Via Command
python runner.py https://youtube.com/watch?v=VIDEO_ID

# Option 3: Via Telegram
/upload https://youtube.com/watch?v=VIDEO_ID
```

### To Upload to YouTube:
1. Wait for clip in Telegram
2. Click "✅ Upload to YouTube"
3. Video uploads automatically
4. Get YouTube URL

---

## 🔑 Key Points

- ✅ **start_all.bat** - Use for full system
- ✅ **stop_all.bat** - Stop everything cleanly
- ✅ Wait 10 seconds after starting services
- ✅ Check all 4 windows opened successfully
- ✅ Dashboard: http://localhost:5173

---

**Created:** February 7, 2026  
**Version:** 1.0  
**Status:** ✅ Tested and Working
