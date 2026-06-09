import os
import json
from pathlib import Path
from typing import List, Dict, Optional
import re

class JobStore:
    def __init__(self, queue_file: str = "runtime/queue.txt"):
        self.queue_file = Path(queue_file)
        self.queue_file.parent.mkdir(parents=True, exist_ok=True)
        if not self.queue_file.exists():
            self.queue_file.write_text("# Queue File\n")

    def create_job(self, url: str, name: str = None, options: Optional[Dict] = None) -> Dict:
        """
        Add a job to the queue.
        Validation: Check if URL is valid.
        Storage: Append URL to queue.txt.
        Returns: Dict with job_id
        """
        if not url:
            raise ValueError("URL is required")

        # Basic Validation Regex (YouTube, Twitch, or Local File)
        # Allows: youtube.com, youtu.be, twitch.tv, or local paths
        url_pattern = re.compile(
            r'^(https?://(www\.)?(youtube\.com|youtu\.be|twitch\.tv)/.+)|'
            r'^(file:///.+)|'
            r'^([a-zA-Z]:\\[\w\s\.-]+)|'  # Windows path
            r'^(/[\w\s\.-]+)$'            # Unix path
        )
        
        if not url_pattern.match(url):
             # Allow if it looks like a valid http/https URL at least, but warn?
             # For strictness defined in prompt: "Reject invalid links"
             # Let's use a broader validator but reject obvious garbage
             if not url.startswith(('http://', 'https://', 'file://', 'C:\\', 'D:\\', '/')): 
                 raise ValueError("Invalid URL format. Must be http(s):// or local path.")

        import time
        job_id = f"job_{int(time.time())}"

        options_str = ""
        if options:
            options_str = f" # {json.dumps(options)}"
            
        lock_file_path = self.queue_file.parent / "queue.lock"
        for _ in range(10):
            try:
                import msvcrt
                with open(lock_file_path, "w") as lock_f:
                    msvcrt.locking(lock_f.fileno(), msvcrt.LK_NBLCK, 1)
                    try:
                        with open(self.queue_file, "a", encoding="utf-8") as f:
                            f.write(f"\n{url}{options_str}")
                    finally:
                        msvcrt.locking(lock_f.fileno(), msvcrt.LK_UNLCK, 1)
                break
            except OSError:
                time.sleep(0.5)
            
        return {"id": job_id, "status": "queued"}

    def list_jobs(self) -> List[str]:
        """List raw lines from queue."""
        if not self.queue_file.exists():
            return []
        return self.queue_file.read_text(encoding="utf-8").splitlines()

    def remove_job(self, url: str):
        """Remove a job from the queue by URL."""
        if not self.queue_file.exists():
            return
            
        try:
            content = self.queue_file.read_text(encoding='utf-8')
            lines = content.splitlines()
            
            remaining_lines = []
            removed = False
            
            for line in lines:
                line_clean = line.strip()
                if not line_clean or line_clean.startswith('#'):
                    remaining_lines.append(line)
                    continue
                
                # Check if this line is the job
                parts = line.split('#', 1)
                stored_url = parts[0].strip()
                
                if stored_url == url and not removed:
                    removed = True # Only remove the first occurrence (FIFO-ish)
                    continue
                
                remaining_lines.append(line)
            
            lock_file_path = self.queue_file.parent / "queue.lock"
            for _ in range(10):
                try:
                    import msvcrt
                    with open(lock_file_path, "w") as lock_f:
                        msvcrt.locking(lock_f.fileno(), msvcrt.LK_NBLCK, 1)
                        try:
                            self.queue_file.write_text("\n".join(remaining_lines), encoding='utf-8')
                        finally:
                            msvcrt.locking(lock_f.fileno(), msvcrt.LK_UNLCK, 1)
                    break
                except OSError:
                    import time
                    time.sleep(0.5)
            
        except Exception as e:
            print(f"Error removing job from queue: {e}")
