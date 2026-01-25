import os
import json
from pathlib import Path
from typing import List, Dict, Optional

class JobStore:
    def __init__(self, queue_file: str = "runtime/queue.txt"):
        self.queue_file = Path(queue_file)
        self.queue_file.parent.mkdir(parents=True, exist_ok=True)
        if not self.queue_file.exists():
            self.queue_file.write_text("# Queue File\n")

    def create_job(self, url: str, options: Optional[Dict] = None) -> str:
        """
        Add a job to the queue.
        Validation: Check if URL is valid.
        Storage: Append URL to queue.txt.
        Options: Currently runner.py reads URLs. 
                 Phase 2.2 will need runner to parse options.
                 For now, we store options as a JSON comment line OR append to URL?
                 Strategy: Store as line `URL # options_json`
        """
        if not url:
            raise ValueError("URL is required")

        options_str = ""
        if options:
            options_str = f" # {json.dumps(options)}"
            
        with open(self.queue_file, "a", encoding="utf-8") as f:
            f.write(f"\n{url}{options_str}")
            
        return "queued"

    def list_jobs(self) -> List[str]:
        """List raw lines from queue."""
        if not self.queue_file.exists():
            return []
        return self.queue_file.read_text(encoding="utf-8").splitlines()
