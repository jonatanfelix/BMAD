import time
import json
import logging
from pathlib import Path
from typing import Optional, Tuple, Dict

logger = logging.getLogger(__name__)

class QueueManager:
    """
    Manages the job queue (FIFO).
    - Reads from runtime/queue.txt
    - Moves processed jobs to runtime/history.txt
    """
    def __init__(self, runtime_dir: Path):
        self.queue_file = runtime_dir / "queue.txt"
        self.history_file = runtime_dir / "history.txt"
        self.lock_file = runtime_dir / "queue.lock"
        
        # Ensure files exist
        self.queue_file.parent.mkdir(parents=True, exist_ok=True)
        if not self.queue_file.exists():
            self.queue_file.write_text("# Queue Inbox\n", encoding='utf-8')
        if not self.history_file.exists():
            self.history_file.write_text("# Job History\n", encoding='utf-8')

    def pop_next_job(self) -> Optional[Tuple[str, Dict]]:
        """
        Get next job from queue and remove it from the file.
        Returns (url, options_dict) or None.
        """
        if not self.queue_file.exists():
            return None

        # Simple blocking read-modify-write (Not fully atomic but sufficient for single worker)
        # For concurrency in 3.2, we might need file locking or DB. Use simple check for now.
        
        try:
            content = self.queue_file.read_text(encoding='utf-8')
            lines = content.splitlines()
            
            remaining_lines = []
            next_job = None
            
            for i, line in enumerate(lines):
                line_clean = line.strip()
                if not line_clean or line_clean.startswith('#'):
                    remaining_lines.append(line)
                    continue
                
                if next_job is None:
                    # Found our job
                    parts = line.split('#', 1)
                    url = parts[0].strip()
                    options = {}
                    if len(parts) > 1:
                        try:
                            options = json.loads(parts[1].strip())
                        except json.JSONDecodeError:
                            logger.warning(f"Invalid options in queue: {line}")
                    
                    next_job = (url, options)
                    # Do NOT append to remaining_lines (effectively removing it)
                else:
                     remaining_lines.append(line)
            
            if next_job:
                # Rewrite queue without the popped job
                self.queue_file.write_text("\n".join(remaining_lines) + "\n", encoding='utf-8')
                return next_job
            
            return None

        except Exception as e:
            logger.error(f"Queue read error: {e}")
            return None

    def archive_job(self, url: str, options: Dict, status: str, job_id: str):
        """Append job to history file with timestamp."""
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        entry = {
            "timestamp": timestamp,
            "job_id": job_id,
            "status": status,
            "url": url,
            "options": options
        }
        with open(self.history_file, "a", encoding='utf-8') as f:
            f.write(json.dumps(entry) + "\n")
