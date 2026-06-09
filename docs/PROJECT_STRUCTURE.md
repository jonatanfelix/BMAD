

# BMAD Project Structure - CORRECTED VERSION

> **⚠️ CRITICAL CLARIFICATION**: This project has a **COMPLEX NESTED STRUCTURE** with files in multiple locations!

---

## 🔴 Current Structure Problem

**Ada duplikasi folder yang membingungkan:**

```
autoclip.up/                           ← ROOT PROJECT
├── BMAD/                              ← PRIMARY BMAD FOLDER (18,263 files)
│   ├── BMAD/                          ← ⚠️ NESTED DUPLICATE FOLDER (900 files)
│   │   ├── runtime/                   ← Runtime jobs di nested folder
│   │   └── ...                        ← Old/duplicate files
│   ├── modules/                       ← ✅ Active Python modules
│   ├── runtime/                       ← ✅ Active runtime (1,678 files)
│   ├── ui/                            ← ✅ Active Flask + React
│   ├── prompts/                       ← ✅ AI prompts
│   ├── tests/                         ← ✅ Test files
│   └── runner.py                      ← ✅ Worker process
│
├── config/                            ← ⚠️ DUPLICATE - Config di luar BMAD
├── runtime/                           ← ⚠️ DUPLICATE - Runtime di luar BMAD  
├── ui/                                ← ⚠️ DUPLICATE - UI di luar BMAD
├── prompts/                           ← ⚠️ DUPLICATE - Prompts di luar BMAD
├── tests/                             ← ⚠️ DUPLICATE - Tests di luar BMAD
│
├── test_cors.py                       ← ✅ Test scripts di root
├── test_backend_direct.bat            ← ✅ Batch scripts di root
└── requirements.txt                   ← ??? Which one is active?
```

---

## ✅ ACTIVE vs DUPLICATE Files

### 1. **Primary BMAD Folder** (Yang Aktif)
**Location**: `autoclip.up/BMAD/`

**Active Files**:
- ✅ `BMAD/modules/` - Core Python modules (26 files)
- ✅ `BMAD/runtime/jobs/` - Job processing (1,678 files)
- ✅ `BMAD/ui/app.py` - Flask server
- ✅ `BMAD/ui/frontend/` - React UI
- ✅ `BMAD/runner.py` - Worker process
- ✅ `BMAD/restart_bmad.bat` - Startup script
- ✅ `BMAD/requirements.txt` - Python deps

### 2. **Nested BMAD/BMAD/** (Duplikat/Old)
**Location**: `autoclip.up/BMAD/BMAD/`

**Contains**:
- ⚠️ 900 old/duplicate files
- ⚠️ `BMAD/BMAD/runtime/` - Old runtime folder
- ⚠️ Example: Log path `BMAD\BMAD\runtime\jobs\job_1769847536\job.log`

**❓ Status**: Kemungkinan leftover dari migration atau copy-paste error

### 3. **Root Level Duplicates**
**Location**: `autoclip.up/config/`, `autoclip.up/runtime/`, etc.

**Files**:
- `autoclip.up/config/` vs `BMAD/config/`
- `autoclip.up/runtime/` vs `BMAD/runtime/` vs `BMAD/BMAD/runtime/`
- `autoclip.up/ui/` vs `BMAD/ui/`
- `autoclip.up/prompts/` vs `BMAD/prompts/`

---

## 📁 CORRECT Active Structure

Berdasarkan code yang **benar-benar jalan**:

```
autoclip.up/
│
├── 📂 BMAD/                           ← MAIN APPLICATION DIRECTORY
│   │
│   ├── 📂 modules/                    ← Core Python Modules (ACTIVE)
│   │   ├── llm_provider.py           # Groq/Gemini integration
│   │   ├── transcriber.py            # Whisper transcription
│   │   ├── renderer.py               # Video rendering
│   │   ├── downloader_v2.py          # YouTube download
│   │   ├── queue_manager.py          # Job queue
│   │   ├── socket_logger.py          # Real-time logs
│   │   ├── telegram_service.py       # Telegram bot
│   │   ├── uploader.py               # Google Drive upload
│   │   └── ... (26 total files)
│   │
│   ├── 📂 ui/                         ← User Interface (ACTIVE)
│   │   ├── app.py                    # Flask server (Port 5000)
│   │   ├── jobstore.py               # Job state management
│   │   └── 📂 frontend/              # React + Vite
│   │       ├── src/
│   │       │   ├── App.tsx           # Main React app
│   │       │   ├── components/
│   │       │   │   ├── Settings.tsx
│   │       │   │   └── JobCard.tsx
│   │       │   └── main.tsx
│   │       ├── vite.config.ts        # Vite config (no proxy)  
│   │       ├── package.json
│   │       └── tsconfig.json
│   │
│   ├── 📂 runtime/                    ← Job Processing Data (ACTIVE)
│   │   ├── queue.txt                 # Job queue
│   │   ├── history.txt               # Completed jobs
│   │   └── jobs/                     # Individual job folders
│   │       └── job_<timestamp>/
│   │           ├── job.log
│   │           ├── audio.wav
│   │           ├── transcript.json
│   │           ├── analysis.json
│   │           └── clips/
│   │
│   ├── 📂 prompts/                    ← AI Prompt Templates (ACTIVE)
│   │   ├── master_clip_analyzer.txt
│   │   ├── master_clip_analyzer_lightweight.txt
│   │   ├── hook_validator.txt
│   │   └── genre/
│   │       ├── comedy.txt
│   │       ├── educational.txt
│   │       └── storytelling.txt
│   │
│   ├── 📂 config/                     ← Configuration Files (ACTIVE)
│   │   └── app_config.yaml           # Main config
│   │
│   ├── 📂 tests/                      ← Test Suite (ACTIVE)
│   │   ├── test_transcriber.py
│   │   ├── test_lightweight_mode.py
│   │   └── ... (35 test files)
│   │
│   ├── runner.py                      ← Worker Process (ACTIVE)
│   ├── restart_bmad.bat               ← Startup Script (ACTIVE)
│   ├── force_kill.bat                 ← Kill Script (ACTIVE)
│   ├── requirements.txt               ← Python Dependencies (ACTIVE)
│   ├── .env                           ← Environment Variables (ACTIVE)
│   │
│   └── ⚠️ BMAD/                       ← NESTED DUPLICATE (900 files - OLD)
│       └── runtime/                   # Contains old job logs
│
├── 📂 config/                         ← ⚠️ DUPLICATE (Which is active?)
├── 📂 runtime/                        ← ⚠️ DUPLICATE (Which is active?)
├── 📂 ui/                             ← ⚠️ DUPLICATE (Which is active?)
├── 📂 prompts/                        ← ⚠️ DUPLICATE (Which is active?)
│
├── test_cors.py                       ← ✅ Testing Scripts (ROOT)
├── test_backend_direct.bat            ← ✅ Debug Scripts (ROOT)
├── verify_uploader.py                 ← ✅ Verification Scripts (ROOT)
└── .env                               ← ⚠️ DUPLICATE .env file
```

---

## 🔧 Recommended Actions

### 1. **Cleanup Nested BMAD Folder**
```bash
# BACKUP FIRST!
# Then remove duplicate
rm -rf BMAD/BMAD/
```

### 2. **Consolidate Duplicates**
Decision needed - which location is "source of truth"?

**Option A**: Everything in `BMAD/`
```bash
# Move root-level files into BMAD/
mv config/ BMAD/config/
mv runtime/ BMAD/runtime/
mv ui/ BMAD/ui/
mv prompts/ BMAD/prompts/
```

**Option B**: Everything at root level
```bash
# Move BMAD contents to root
mv BMAD/modules/ ./modules/
mv BMAD/runner.py ./runner.py
# ... etc
```

### 3. **Update Import Paths**
After consolidation, update:
- `sys.path.append()` statements
- Import statements in Python files
- Batch script paths
- Config file paths

---

## 🎯 Current Working Paths

**Based on successful execution:**

| Component | Active Path | Status |
|-----------|-------------|--------|
| Flask Backend | `BMAD/ui/app.py` | ✅ Working |
| React Frontend | `BMAD/ui/frontend/` | ✅ Working |
| Worker Process | `BMAD/runner.py` | ✅ Working |
| Modules | `BMAD/modules/` | ✅ Working |
| Config | `BMAD/config/app_config.yaml` | ✅ Working |
| Runtime Jobs | `BMAD/runtime/jobs/` | ✅ Working |
| Transcriber | `BMAD/modules/transcriber.py` | ✅ Working (with int8 fix) |
| CORS Setup | `BMAD/ui/app.py` L32-37 | ✅ Working |

**Startup Commands:**
```bash
# These work from autoclip.up/ root:
.\test_backend_direct.bat      # Launches BMAD/ui/app.py
BMAD\restart_bmad.bat          # Launches all services
BMAD\force_kill.bat            # Kills all processes
```

---

## 📊 File Count Analysis

| Location | Files | Notes |
|----------|-------|-------|
| `BMAD/` | 18,263 | Main project + nested duplicate |
| `BMAD/BMAD/` | 900 | Nested duplicate (old?) |
| `BMAD/runtime/jobs/` | 1,678 | Active job processing |
| `BMAD/modules/` | 26 | Core Python modules |
| `BMAD/ui/frontend/` | 68 | React components |
| `BMAD/tests/` | 35 | Test files |
| Root level | 44 files | Scripts, configs, docs |

**Total Project Size**: ~20,000 files (including duplicates and node_modules)

---

## 🚨 Issues to Resolve

1. **Nested `BMAD/BMAD/`** - 900 duplicate files consuming space
2. **Multiple `runtime/` folders** - Confusion about where jobs are stored
3. **Duplicate configs** - Which `.env`, `config/`, `prompts/` is active?
4. **Import path issues** - Risk of importing wrong module version
5. **Deployment confusion** - Which files to deploy?

---

## ✅ Quick Health Check

Run this to verify active paths:

```python
# test_structure.py
import sys
from pathlib import Path

print("Python sys.path:")
for p in sys.path[:5]:
    print(f"  - {p}")

print("\nImport test:")
try:
    from modules.transcriber import transcribe_audio
    print("  ✅ modules.transcriber found")
except ImportError as e:
    print(f"  ❌ {e}")

print("\nConfig check:")
config_paths = [
    Path("config/app_config.yaml"),
    Path("BMAD/config/app_config.yaml")
]
for p in config_paths:
    status = "✅ EXISTS" if p.exists() else "❌ MISSING"
    print(f"  {status}: {p}")
```

---

## 📝 Migration Recommendation

**Suggested Final Structure:**

```
autoclip.up/                   ← Project root
├── .venv/                     ← Virtual environment
├── .env                       ← Environment variables (ONE copy)
├── requirements.txt           ← Dependencies (ONE copy)
│
├── src/                       ← All Python source code
│   ├── modules/               ← Core modules
│   ├── ui/                    ← Flask + React
│   ├── runner.py              ← Worker
│   └── __init__.py
│
├── config/                    ← Configuration (ONE location)
│   └── app_config.yaml
│
├── prompts/                   ← AI prompts (ONE location)
├── runtime/                   ← Runtime data (ONE location)
├── tests/                     ← Tests (ONE location)
│
├── scripts/                   ← Batch/utility scripts
│   ├── restart_bmad.bat
│   ├── force_kill.bat
│   └── test_*.py
│
└── docs/                      ← Documentation
    └── STRUCTURE.md
```

---

**Last Updated**: 2026-02-05 11:35 UTC+7  
**Status**: ⚠️ Structure needs cleanup - Multiple duplicate folders detected
