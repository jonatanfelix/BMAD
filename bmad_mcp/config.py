"""
BMAD MCP Server — Configuration
"""
import os
from pathlib import Path

# Root of the BMAD project
BMAD_ROOT = Path(__file__).parent.parent

# Runtime paths
RUNTIME_DIR = BMAD_ROOT / "runtime"
JOBS_DIR = RUNTIME_DIR / "jobs"
QUEUE_FILE = RUNTIME_DIR / "queue.txt"
HISTORY_FILE = RUNTIME_DIR / "history.txt"
MCP_DB_PATH = RUNTIME_DIR / "bmad_mcp.db"

# Config
CONFIG_PATH = BMAD_ROOT / "config" / "app_config.yaml"

# Environment overrides
BMAD_BASE_URL = os.environ.get("BMAD_BASE_URL", "http://localhost:5000")

# Ensure runtime dirs
JOBS_DIR.mkdir(parents=True, exist_ok=True)
