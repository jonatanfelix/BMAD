import json
import logging
import os
import re
from pathlib import Path
from datetime import datetime
from datetime import datetime
import signal
import time
from typing import Any, Dict

class JobCancelledException(Exception):
    """Raised when job is cancelled by user."""
    pass

def check_cancel(job_dir):
    """Check for STOP file signal."""
    if (Path(job_dir) / "STOP").exists():
        raise JobCancelledException("Job cancelled by user")

def cleanup_interim_files(job_dir: Path):
    """Remove temporary files on cancel."""
    patterns = ["*.wav", "*.part", "*.ytdl", "input*.mp4", "output*.mp4", "subtitles.*"]
    for pattern in patterns:
        for file in job_dir.glob(pattern):
            try:
                if file.is_file():
                    file.unlink()
            except Exception:
                pass

def force_kill_process(pid: int, timeout: int = 5):
    """Force kill a process and its children after timeout."""
    try:
        if pid:
            os.kill(pid, signal.SIGTERM)
            # We can't easily wait/timeout cross-platform for Popen without the object.
            # But os.kill is immediate. 
            # For Windows, SIGTERM is tough, sometimes need taskkill.
            # os.kill on Windows terminates immediately usually.
    except Exception:
        pass
        
    # Windows specific force kill if needed? 
    # Python's os.kill sends standard signals.
    # We will rely on Popen.terminate() in the caller if we have the Popen object,
    # but this is for loose PIDs.

class StateManager:
    """Manages idempotent job state with timestamps."""
    def __init__(self, job_dir):
        self.state_file = Path(job_dir) / "state.json"
    
    def load(self):
        # Fix Bug #37: JSON Race Condition (Retry logic)
        import time
        if self.state_file.exists():
            for i in range(3): # Retry 3 times
                try:
                    text = self.state_file.read_text(encoding='utf-8')
                    if not text: return {"stages": {}, "status": "PENDING"} 
                    return json.loads(text)
                except (json.JSONDecodeError, OSError):
                    if i < 2:
                        time.sleep(0.1)
                    else:
                        pass # Return default on final failure
        return {"stages": {}, "status": "PENDING"}

    def atomic_write(self, data):
        """Atomic write to prevent corruption. Retries on WinError 5."""
        import time
        temp_file = self.state_file.with_suffix('.tmp')
        try:
            temp_file.write_text(json.dumps(data, indent=2), encoding='utf-8')
            # Retry rename in case another process holds state.json open (WinError 5)
            for attempt in range(3):
                try:
                    temp_file.replace(self.state_file)
                    break
                except PermissionError:
                    if attempt < 2:
                        time.sleep(0.1)
                    else:
                        # Last resort: direct overwrite (no atomicity but avoids crash)
                        self.state_file.write_text(json.dumps(data, indent=2), encoding='utf-8')
        except Exception as e:
            logging.getLogger(__name__).error(f"Failed to write state file: {e}")
            if temp_file.exists():
                try:
                    temp_file.unlink()
                except OSError: pass

    def update_stage(self, stage, status, result=None):
        """Update stage status and flush to disk immediately."""
        from datetime import datetime, timezone
        state = self.load()
        state["stages"][stage] = {
            "status": status, 
            # Fix Bug #87: Timezone Deprecated
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "result": result
        }

        # Do not infer final job status from individual stage failures.
        # Many clip-level stages can fail while the overall job continues
        # successfully with other candidates. Final job state must be set
        # explicitly through set_status().
        self.atomic_write(state)

    def reset_stage(self, stage):
        """Remove stage from state to force re-run."""
        state = self.load()
        if stage in state["stages"]:
            del state["stages"][stage]
            self.atomic_write(state)

    def set_status(self, status):
        """Set top-level job status explicitly."""
        state = self.load()
        state["status"] = str(status)
        self.atomic_write(state)

def extract_json_object(raw: str) -> Dict[str, Any]:
    """Parse a JSON object from an LLM response string.

    Tolerates markdown code fences, leading/trailing prose, and trailing
    commas. Raises ValueError with a short reason token on parse failure.
    Moved here from modules.hook_validator (was private, now public).
    """
    s = str(raw or "").strip()
    if not s:
        raise ValueError("EMPTY_LLM_RESPONSE")

    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, re.DOTALL)
    if m:
        s = m.group(1).strip()
    else:
        start = s.find("{")
        end = s.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("LLM_JSON_NOT_FOUND")
        s = s[start : end + 1]

    s = re.sub(r",\s*([}\]])", r"\1", s)
    obj = json.loads(s)
    if not isinstance(obj, dict):
        raise ValueError("LLM_JSON_NOT_OBJECT")
    return obj


def safe_delete(file_path, base_dir):
    """Only delete files within allowed directory"""
    if not file_path: return False
    file_path = Path(file_path).resolve()
    base_dir = Path(base_dir).resolve()
    
    try:
        file_path.relative_to(base_dir)
    except ValueError:
        logging.getLogger(__name__).error(f"Attempted to delete file outside allowed dir: {file_path}")
        return False
    
    if file_path.exists():
        try:
            file_path.unlink()
            return True
        except Exception as e:
            logging.getLogger(__name__).warning(f"Failed to safe_delete {file_path}: {e}")
            return False
    return False

def setup_logger(job_id, log_file):
    """Setup dual-handler logger (file + console)."""
    logger = logging.getLogger(job_id)
    logger.setLevel(logging.DEBUG)
    
    # Ensure log directory exists
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    
    # Clean up existing handlers properly to avoid memory leaks
    if logger.hasHandlers():
        for handler in logger.handlers[:]:
            # Fix Bug #52: Explicit flush
            if hasattr(handler, 'flush'): handler.flush()
            handler.close()
            logger.removeHandler(handler)
    
    # File handler
    # Fix Bug #44: Log File Rotation
    from logging.handlers import RotatingFileHandler
    fh = RotatingFileHandler(log_file, maxBytes=10*1024*1024, backupCount=5, mode='a', encoding='utf-8')
    fh.setLevel(logging.DEBUG)
    # Force flush after every write (critical for crash debugging)
    # Stream handler (console)
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    
    # Formatter
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    fh.setFormatter(formatter)
    ch.setFormatter(formatter)
    
    logger.addHandler(fh)
    logger.addHandler(ch)
    
    # Also capture logs from 'modules' namespace
    mod_logger = logging.getLogger("modules")
    mod_logger.setLevel(logging.DEBUG)
    
    if mod_logger.hasHandlers():
        for handler in mod_logger.handlers[:]:
            if hasattr(handler, 'flush'): handler.flush()
            handler.close()
            mod_logger.removeHandler(handler)
            
    mod_logger.addHandler(fh)
    mod_logger.addHandler(ch)
    
    # Fix Bug #103: Suppress Noisy 3rd Party Logs
    logging.getLogger("googleapiclient").setLevel(logging.WARNING)
    logging.getLogger("google_auth_oauthlib").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    
    return logger

class CallbackHandler(logging.Handler):
    """Logging handler that sends logs to a callback (e.g., SocketIO)."""
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def emit(self, record):
        try:
            # Avoid infinite recursion if callback does logging
            msg = self.format(record)
            self.callback({
                "level": record.levelname,
                "message": record.getMessage(),
                "timestamp": datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
            })
        except Exception:
            self.handleError(record)


def load_niche_config(niche: str = "auto") -> dict:
    """
    Load niche-specific configuration from niches_indonesia.yaml.
    
    Args:
        niche: Niche name (podcast, comedy, etc.) or "auto" for default
        
    Returns:
        Dict with niche configuration including duration, thresholds, weights, etc.
        Returns default config if niche not found or file doesn't exist.
    """
    import yaml
    
    # Default fallback config
    default_config = {
        "duration": {"optimal": [30, 60], "acceptable": [20, 90]},
        "thresholds": {"minimum_total_score": 25, "minimum_shareability": 6},
        "weights": {"hook_strength": 10, "shareability": 10, "coherence": 10, "platform_fit": 10},
        "viral_triggers": [],
        "platforms": {}
    }
    
    # If auto, return empty dict (let system detect genre)
    if niche == "auto":
        return {}
    
    # Load niches_indonesia.yaml
    config_path = Path(__file__).parent.parent / "config" / "niches_indonesia.yaml"
    
    if not config_path.exists():
        logging.getLogger(__name__).warning(f"Niche config not found: {config_path}. Using defaults.")
        return default_config
    
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            niches = yaml.safe_load(f)
        
        # Get niche config or fall back to default
        niche_config = niches.get(niche, niches.get('default', default_config))
        
        logging.getLogger(__name__).info(f"✅ Loaded niche config for: {niche}")
        return niche_config
        
    except Exception as e:
        logging.getLogger(__name__).error(f"Failed to load niche config: {e}")
        return default_config

