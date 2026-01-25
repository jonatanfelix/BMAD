import json
import logging
import os
from pathlib import Path
from datetime import datetime

class StateManager:
    """Manages idempotent job state with timestamps."""
    def __init__(self, job_dir):
        self.state_file = Path(job_dir) / "state.json"
    
    def load(self):
        if self.state_file.exists():
            try:
                return json.loads(self.state_file.read_text(encoding='utf-8'))
            except json.JSONDecodeError:
                pass
        return {"stages": {}, "status": "PENDING"}

    def update_stage(self, stage, status, result=None):
        """Update stage status and flush to disk immediately."""
        state = self.load()
        state["stages"][stage] = {
            "status": status, 
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "result": result
        }
        
        # If any stage failed, mark global status
        if status == "FAILED":
            state["status"] = "FAILED"
        
        self.state_file.write_text(json.dumps(state, indent=2), encoding='utf-8')

    def reset_stage(self, stage):
        """Remove stage from state to force re-run."""
        state = self.load()
        if stage in state["stages"]:
            del state["stages"][stage]
            self.state_file.write_text(json.dumps(state, indent=2), encoding='utf-8')

def setup_logger(job_id, log_file):
    """Setup dual-handler logger (file + console)."""
    logger = logging.getLogger(job_id)
    logger.setLevel(logging.DEBUG)
    
    # Ensure log directory exists
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    
    # File handler
    fh = logging.FileHandler(log_file, mode='a', encoding='utf-8')
    fh.setLevel(logging.DEBUG)
    
    # Stream handler (console)
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    
    # Formatter
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    fh.setFormatter(formatter)
    ch.setFormatter(formatter)
    
    # Prevent duplicate handlers
    if logger.hasHandlers():
        logger.handlers.clear()
    
    logger.addHandler(fh)
    logger.addHandler(ch)
    
    return logger
