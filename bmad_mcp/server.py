"""
BMAD MCP Server — FastMCP Entrypoint (Production Hardened)
Run: python -m bmad_mcp.server

Features: 17 tools, correlation IDs, structured logging, Gemini budget tracking.
"""
import sys
import os
import time
import subprocess
from pathlib import Path

# Ensure BMAD root is on Python path
BMAD_ROOT = Path(__file__).parent.parent
if str(BMAD_ROOT) not in sys.path:
    sys.path.insert(0, str(BMAD_ROOT))

from mcp.server.fastmcp import FastMCP

# ─── Logging Setup ────────────────────────────────────────────
from bmad_mcp.logging_middleware import setup_mcp_logging, traced_tool
mcp_logger = setup_mcp_logging()

# Initialize server
mcp = FastMCP("bmad")

# ─── Import tool functions ────────────────────────────────────
from bmad_mcp.tools.jobs import (
    bmad_submit_job, bmad_get_job_status, bmad_list_jobs, bmad_wait_for_job
)
from bmad_mcp.tools.artifacts import (
    bmad_get_moments, bmad_get_outputs, bmad_tail_log, bmad_get_clip_text_pack
)
from bmad_mcp.tools.evaluation import (
    bmad_generate_text_pack, bmad_evaluate_clarity
)
from bmad_mcp.tools.upload import bmad_upload_clip_to_youtube
from bmad_mcp.tools.sources import yt_list_new_uploads, bmad_register_sources
from bmad_mcp.tools.orchestration import bmad_daily_quota_run
from bmad_mcp import db
from bmad_mcp.config import RUNTIME_DIR, QUEUE_FILE


# ─── Register Tools ──────────────────────────────────────────

# Job Control
@mcp.tool()
@traced_tool
def submit_job(url: str, niche: str = "auto", provider: str = "gemini_cli"):
    """Submit a video URL to the BMAD pipeline for processing. Returns a predictable job_id."""
    return bmad_submit_job(url, niche=niche, provider=provider)

@mcp.tool()
@traced_tool
def get_job_status(job_id: str):
    """Get current processing status of a BMAD job."""
    return bmad_get_job_status(job_id)

@mcp.tool()
@traced_tool
def list_jobs(limit: int = 20):
    """List recent BMAD jobs with their statuses."""
    return bmad_list_jobs(limit=limit)

@mcp.tool()
@traced_tool
def wait_for_job(job_id: str, timeout_sec: int = 3600):
    """Poll and wait until a job reaches COMPLETED, WAITING_APPROVAL, or FAILED."""
    return bmad_wait_for_job(job_id, timeout_sec=timeout_sec)


# Artifact Readers
@mcp.tool()
@traced_tool
def get_moments(job_id: str):
    """Read final timestamps (moments.json) for a job."""
    return bmad_get_moments(job_id)

@mcp.tool()
@traced_tool
def get_outputs(job_id: str):
    """List output files (vertical clips, subtitles) for a job."""
    return bmad_get_outputs(job_id)

@mcp.tool()
@traced_tool
def tail_log(job_id: str, lines: int = 200):
    """Read the last N lines from a job's log file."""
    return bmad_tail_log(job_id, lines=lines)

@mcp.tool()
@traced_tool
def get_clip_text_pack(job_id: str):
    """Read the clip text pack (pre/post context + transcript per clip)."""
    return bmad_get_clip_text_pack(job_id)


# Evaluation
@mcp.tool()
@traced_tool
def generate_text_pack(job_id: str):
    """Synthesize clip_text_pack.json from existing job artifacts (moments + candidates + transcript)."""
    return bmad_generate_text_pack(job_id)

@mcp.tool()
@traced_tool
def evaluate_clarity(job_id: str):
    """Run Cold Viewer Test on a job's clips. Returns KEEP/BORDERLINE/DROP per clip + overall decision."""
    return bmad_evaluate_clarity(job_id)


# Upload
@mcp.tool()
@traced_tool
def upload_clip(job_id: str, clip_no: int, title: str, description: str = "", tags: str = "", privacy: str = "private"):
    """Upload a specific clip to YouTube with idempotency. Tags: comma-separated string."""
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else []
    return bmad_upload_clip_to_youtube(job_id, clip_no, title, description, tag_list, privacy)


# Source Discovery
@mcp.tool()
@traced_tool
def list_channel_uploads(channel_id: str, max_results: int = 15):
    """Fetch recent videos from a YouTube channel via RSS feed (free, no API quota)."""
    return yt_list_new_uploads(channel_id, max_results=max_results)

@mcp.tool()
@traced_tool
def register_sources(sources: list):
    """Register source videos in DB for tracking. Each item needs source_id, url, and optional title/channel_id."""
    return bmad_register_sources(sources)


# Orchestration
@mcp.tool()
@traced_tool
def daily_quota_run(
    target_uploads: int = 4,
    source_channel_id: str = "",
    max_source_to_try: int = 20,
    max_attempts_per_source: int = 3,
    max_jobs_per_day: int = 40,
    upload_privacy: str = "public",
    dry_run: bool = False,
):
    """
    Run autonomous daily upload pipeline.
    Discovers sources, processes videos, evaluates quality, and uploads until target is met.
    Has 3 anti-infinite guards: max_source_to_try, max_attempts_per_source, max_jobs_per_day.
    """
    return bmad_daily_quota_run(
        target_uploads=target_uploads,
        source_channel_id=source_channel_id,
        max_source_to_try=max_source_to_try,
        max_attempts_per_source=max_attempts_per_source,
        max_jobs_per_day=max_jobs_per_day,
        upload_privacy=upload_privacy,
        dry_run=dry_run,
    )


# ─── Hardening Tools ─────────────────────────────────────────

@mcp.tool()
@traced_tool
def health_check():
    """
    Verify BMAD system health: worker daemon, DB, queue, disk space, and YouTube auth.
    Returns a structured status report.
    """
    checks = {}

    # Check 1: Worker daemon running (look for python runner.py process)
    try:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq python.exe", "/FO", "CSV"],
            capture_output=True, text=True, timeout=5
        )
        python_procs = result.stdout.count("python.exe")
        checks["worker_daemon"] = {
            "status": "OK" if python_procs > 1 else "WARNING",
            "python_processes": python_procs,
            "note": "Multiple python processes suggest worker is running" if python_procs > 1 else "Worker may not be running"
        }
    except Exception as e:
        checks["worker_daemon"] = {"status": "ERROR", "error": str(e)}

    # Check 2: Queue file readable
    try:
        if QUEUE_FILE.exists():
            lines = QUEUE_FILE.read_text(encoding="utf-8").splitlines()
            pending = [l for l in lines if l.strip() and not l.strip().startswith("#")]
            checks["queue"] = {"status": "OK", "pending_jobs": len(pending)}
        else:
            checks["queue"] = {"status": "WARNING", "note": "queue.txt not found"}
    except Exception as e:
        checks["queue"] = {"status": "ERROR", "error": str(e)}

    # Check 3: SQLite DB
    try:
        quota = db.get_daily_quota()
        budget = db.get_gemini_budget()
        checks["database"] = {
            "status": "OK",
            "path": str(db.MCP_DB_PATH),
            "daily_uploads": f"{quota['uploaded_count']}/{quota['target']}",
            "gemini_calls": f"{budget['calls_made']}/{budget['daily_limit']}",
        }
    except Exception as e:
        checks["database"] = {"status": "ERROR", "error": str(e)}

    # Check 4: Disk space
    try:
        import shutil
        usage = shutil.disk_usage(str(BMAD_ROOT))
        free_gb = usage.free / (1024**3)
        checks["disk"] = {
            "status": "OK" if free_gb > 5 else "WARNING",
            "free_gb": round(free_gb, 1),
        }
    except Exception as e:
        checks["disk"] = {"status": "ERROR", "error": str(e)}

    # Check 5: YouTube auth
    try:
        creds_path = BMAD_ROOT / "config" / "youtube_credentials_javierphantom31gmailcom.json"
        checks["youtube_auth"] = {
            "status": "OK" if creds_path.exists() else "MISSING",
            "credentials_file": creds_path.name,
        }
    except Exception as e:
        checks["youtube_auth"] = {"status": "ERROR", "error": str(e)}

    # Overall
    statuses = [c.get("status", "UNKNOWN") for c in checks.values()]
    if all(s == "OK" for s in statuses):
        overall = "HEALTHY"
    elif "ERROR" in statuses:
        overall = "DEGRADED"
    else:
        overall = "WARNING"

    return {"overall": overall, "checks": checks}


@mcp.tool()
@traced_tool
def get_gemini_budget():
    """Get today's Gemini API usage: calls made, tokens used, and remaining budget."""
    budget = db.get_gemini_budget()
    budget["remaining_calls"] = budget["daily_limit"] - budget["calls_made"]
    return budget


# ─── Entrypoint ──────────────────────────────────────────────
if __name__ == "__main__":
    mcp_logger.info("🚀 BMAD MCP Server starting (Production Hardened)")
    mcp.run(transport="stdio")
