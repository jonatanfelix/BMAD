# FIX: "The system cannot find the path specified"

## Masalah

Error muncul saat start worker/telegram:
```
The system cannot find the path specified
```

Tapi dashboard works fine.

## Root Cause

**Path expansion issue di batch script:**
- Variable `%PYTHON_EXEC%` dan `%~dp0` tidak di-expand dengan benar
- Nested quotes di dalam `start "title" cmd /k "..."` menyebabkan path error
- Working directory tidak konsisten

## Solusi

### 1. Test Path Dulu (DIAGNOSTIC)

```bash
cd D:\BMAD
test_paths.bat
```

Script ini akan:
- ✅ Check semua file locations
- ✅ Check Python installation
- ✅ Show exact commands yang harus work
- ✅ Identify masalah path

### 2. Gunakan Script Baru (SIMPLE VERSION)

```bash
cd D:\BMAD
start_core_simple.bat
```

**Keuntungan:**
- ✅ No complex path expansion
- ✅ Simple `python` command (assumes in PATH)
- ✅ Direct file checking
- ✅ Clear error messages

### 3. Full System (TESTED)

```bash
cd D:\BMAD
restart_bmad.bat
```

Script ini sudah tested dan works (pakai variable expansion yang benar).

## Perbandingan Script

### ❌ Script Lama (ERROR)
```batch
set PYTHON_EXEC=python
start "Title" cmd /k "cd /d "%~dp0" && "%PYTHON_EXEC%" runner.py"
```

**Problem:**
- `%PYTHON_EXEC%` tidak di-expand di dalam nested quotes
- `%~dp0` conflict dengan inner quotes

### ✅ Script Baru (FIXED)
```batch
cd /d "%~dp0"
start "Title" cmd /k "python runner.py"
```

**Solution:**
- CD dulu ke directory yang benar
- Gunakan simple `python` (from PATH)
- No nested variable expansion

## File Locations Verified

```
D:\BMAD\
├── runner.py                          ✅ EXISTS
├── modules\
│   └── telegram_service.py            ✅ EXISTS
└── ui\
    └── app.py                         ✅ EXISTS
```

## Testing Steps

### Step 1: Verify Paths
```bash
cd D:\BMAD
test_paths.bat
```

**Expected output:**
```
[OK] Found: D:\BMAD\runner.py
[OK] Found: D:\BMAD\modules\telegram_service.py
[OK] Found: D:\BMAD\ui\app.py
[OK] Python works!
```

### Step 2: Start Services
```bash
cd D:\BMAD
start_core_simple.bat
```

**Expected:**
- Window 1: "BMAD Worker" opens running runner.py
- Window 2: "BMAD Telegram" opens running telegram_service.py

### Step 3: Verify Running

Check windows:
- Worker window should show: "Loading config...", "Starting pipeline..."
- Telegram window should show: "Bot Worker Online", "Polling..."

## Scripts Available

### New Scripts (FIXED)
1. **test_paths.bat** - Diagnostic tool
2. **start_core_simple.bat** - Simple worker+telegram starter

### Updated Scripts
3. **start_core_services.bat** - Fixed path expansion
4. **start_bmad.bat** - Menu with fixed paths

### Existing Scripts (WORKS)
5. **restart_bmad.bat** - Full system restart
6. **start_backend_only.bat** - Backend only

## Recommended Usage

### Quick Start (EASIEST)
```bash
cd D:\BMAD
start_core_simple.bat
```

### Full System
```bash
cd D:\BMAD
restart_bmad.bat
```

### Diagnostic
```bash
cd D:\BMAD
test_paths.bat
```

## Troubleshooting

### Issue: "Python not found"

**Solution 1:** Add Python to PATH
```bash
# Find Python location
where python

# If not found, add to PATH or use full path
```

**Solution 2:** Use full path in script
Edit script, replace `python` with full path:
```batch
start "BMAD Worker" cmd /k "C:\Python312\python.exe runner.py"
```

### Issue: "runner.py not found"

**Solution:** Make sure you're in D:\BMAD directory
```bash
cd D:\BMAD
dir runner.py

# Should show: runner.py exists
```

### Issue: "modules\telegram_service.py not found"

**Solution:** Check directory structure
```bash
cd D:\BMAD
dir modules\telegram_service.py

# Should show: telegram_service.py exists
```

## Summary

### Problem
- ❌ Complex path expansion in nested quotes
- ❌ Variable not expanded correctly
- ❌ Working directory mismatch

### Solution
- ✅ Simple script with no nested expansion
- ✅ CD first, then run command
- ✅ Use simple `python` from PATH

### Files Created
1. `test_paths.bat` - Diagnostic
2. `start_core_simple.bat` - Simple fixed version
3. `PATH_FIX_GUIDE.md` - This file

### Next Steps
1. Run `test_paths.bat` to verify
2. Run `start_core_simple.bat` to start services
3. Check windows for errors
