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
        
        # Wait up to 5 seconds to acquire lock
        next_job = None
        is_corrupt = False
        for _ in range(10):
            try:
                with open(self.lock_file, "w") as lock_f:
                    import msvcrt
                    msvcrt.locking(lock_f.fileno(), msvcrt.LK_NBLCK, 1)
                    try:
                        content = self.queue_file.read_text(encoding='utf-8')
                        lines = content.splitlines()
                        
                        remaining_lines = []
                        next_job = None
                        is_corrupt = False
                        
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
                                        logger.warning(f"CORRUPT QUEUE options: {line}")
                                        is_corrupt = True
                                
                                if is_corrupt:
                                    # Send to deadletter and DO NOT process
                                    with open(self.queue_file.parent / "deadletter.txt", "a", encoding="utf-8") as df:
                                        df.write(line + "\n")
                                    continue # Skip to next available job
                                
                                next_job = (url, options)
                                # Do NOT append to remaining_lines (effectively removing it)
                            else:
                                 remaining_lines.append(line)
                        
                        if next_job or is_corrupt:
                            # Rewrite queue without the popped/corrupted job
                            self.queue_file.write_text("\n".join(remaining_lines) + "\n", encoding='utf-8')
                            
                    finally:
                        msvcrt.locking(lock_f.fileno(), msvcrt.LK_UNLCK, 1)
                
                # Lock successful and released, break retry loop
                if next_job:
                    return next_job
                return None
                
            except OSError:
                time.sleep(0.5)
                
        logger.error("Failed to acquire queue lock after 5 seconds.")
        return None

    def archive_job(self, url: str, options: Dict, status: str, job_id: str, metadata: Dict = None):
        """Append job to history file with timestamp and metadata."""
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        entry = {
            "timestamp": timestamp,
            "job_id": job_id,
            "status": status,
            "url": url,
            "options": options
        }
        
        # Add metadata if provided (even if empty dict)
        if metadata is not None:
            entry.update(metadata)
            
        with open(self.history_file, "a", encoding='utf-8') as f:
            f.write(json.dumps(entry) + "\n")
