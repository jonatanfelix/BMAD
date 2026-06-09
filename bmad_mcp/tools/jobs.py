"""
BMAD MCP Tools — Job Control
Submit, status, list, wait, cancel
Uses Opsi A: Direct queue writer with file lock (no HTTP, no Flask dependency)
"""
import json
import time
import random
import logging
from pathlib import Path
from typing import Dict, Any, Optional, List

from bmad_mcp.config import QUEUE_FILE, JOBS_DIR, RUNTIME_DIR
from bmad_mcp import db

logger = logging.getLogger(__name__)


def bmad_submit_job(
    url: str,
    niche: str = "auto",
    provider: str = "gemini_cli",
    clips_per_video: Optional[int] = None
) -> Dict[str, Any]:
    """
    Submit a BMAD job by writing directly to queue.txt (Opsi A).
    Returns predictable job_id via mcp_job_id mechanism.
    """
    # Generate our own job_id — worker will respect it via mcp_job_id
    job_id = f"job_{int(time.time())}_{random.randint(1000, 9999)}"

    options = {
        "provider": provider,
        "niche": niche,
        "source": "mcp",
        "mcp_job_id": job_id,  # Worker reads this and uses our ID
    }
    if clips_per_video is not None:
        options["clips_per_video"] = clips_per_video

    options_str = f" # {json.dumps(options)}"
    queue_line = f"\n{url}{options_str}"

    # Atomic append with file lock
    lock_file_path = RUNTIME_DIR / "queue.lock"
    acquired = False
    for _ in range(10):
        try:
            import msvcrt
            with open(lock_file_path, "w") as lock_f:
                msvcrt.locking(lock_f.fileno(), msvcrt.LK_NBLCK, 1)
                try:
                    with open(QUEUE_FILE, "a", encoding="utf-8") as f:
                        f.write(queue_line)
                    acquired = True
                finally:
                    msvcrt.locking(lock_f.fileno(), msvcrt.LK_UNLCK, 1)
            break
        except OSError:
            time.sleep(0.5)

    if not acquired:
        return {"error": "Failed to acquire queue lock after 5s"}

    # Record in SQLite
    db.record_job(job_id)

    return {"job_id": job_id, "status": "QUEUED", "url": url}


def bmad_get_job_status(job_id: str) -> Dict[str, Any]:
    """Read runtime/jobs/{job_id}/state.json and return status."""
    job_dir = JOBS_DIR / job_id
    state_file = job_dir / "state.json"

    if not job_dir.exists():
        return {"job_id": job_id, "exists": False, "status": "QUEUED_OR_UNKNOWN"}

    state = {}
    if state_file.exists():
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    return {
        "job_id": job_id,
        "exists": True,
        "state": state,
        "updated_at_epoch": state_file.stat().st_mtime if state_file.exists() else None,
    }


def bmad_list_jobs(limit: int = 20) -> Dict[str, Any]:
    """List recent job IDs sorted by modification time."""
    if not JOBS_DIR.exists():
        return {"jobs": []}

    job_dirs = [p for p in JOBS_DIR.iterdir() if p.is_dir() and p.name.startswith("job_")]
    job_dirs.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    items = []
    for jd in job_dirs[:limit]:
        state_file = jd / "state.json"
        status = None
        if state_file.exists():
            try:
                data = json.loads(state_file.read_text(encoding="utf-8"))
                status = data.get("status") or data.get("state") or data.get("stage")
            except Exception:
                pass
        items.append({"job_id": jd.name, "status": status})

    return {"jobs": items}


def bmad_wait_for_job(
    job_id: str,
    target_states: List[str] = None,
    timeout_sec: int = 3600,
    poll_interval_sec: int = 5
) -> Dict[str, Any]:
    """Poll job status until it reaches a target state or times out."""
    if target_states is None:
        target_states = ["COMPLETED", "WAITING_APPROVAL", "FAILED"]

    start = time.time()
    while time.time() - start < timeout_sec:
        status = bmad_get_job_status(job_id) 
        state_data = status.get("state", {})

        # Check various state key names BMAD uses
        current = (
            state_data.get("status") or
            state_data.get("state") or
            state_data.get("stage") or
            "UNKNOWN"
        )

        if current.upper() in [s.upper() for s in target_states]:
            return {"job_id": job_id, "final_state": current, "elapsed_sec": time.time() - start}

        time.sleep(poll_interval_sec)

    return {"job_id": job_id, "final_state": "TIMEOUT", "elapsed_sec": time.time() - start}
