"""
BMAD MCP — Logging & Correlation ID Middleware
Structured logging with request_id tracing.
"""
import uuid
import logging
import time
from pathlib import Path
from functools import wraps
from typing import Callable, Any
from contextvars import ContextVar

from bmad_mcp.config import BMAD_ROOT

# ─── Correlation ID ──────────────────────────────────────────
_request_id: ContextVar[str] = ContextVar("request_id", default="")

def get_request_id() -> str:
    return _request_id.get() or "no-rid"

def new_request_id() -> str:
    rid = f"mcp-{uuid.uuid4().hex[:8]}"
    _request_id.set(rid)
    return rid

# ─── Structured Formatter ────────────────────────────────────
class MCPFormatter(logging.Formatter):
    def format(self, record):
        record.request_id = get_request_id()
        return super().format(record)

# ─── Setup ────────────────────────────────────────────────────
def setup_mcp_logging(level=logging.INFO):
    """Configure MCP server logging with file + console output."""
    log_dir = BMAD_ROOT / "runtime"
    log_dir.mkdir(exist_ok=True)
    log_file = log_dir / "mcp_server.log"

    formatter = MCPFormatter(
        fmt="%(asctime)s | %(levelname)-5s | %(request_id)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # File handler (append, UTF-8)
    fh = logging.FileHandler(str(log_file), encoding="utf-8")
    fh.setLevel(level)
    fh.setFormatter(formatter)

    # Console handler
    ch = logging.StreamHandler()
    ch.setLevel(level)
    ch.setFormatter(formatter)

    # Root logger for bmad_mcp namespace
    root = logging.getLogger("bmad_mcp")
    root.setLevel(level)
    root.addHandler(fh)
    root.addHandler(ch)

    return root

# ─── Tool Wrapper ─────────────────────────────────────────────
def traced_tool(fn: Callable) -> Callable:
    """Decorator to add correlation ID + timing to MCP tool calls."""
    @wraps(fn)
    def wrapper(*args, **kwargs) -> Any:
        rid = new_request_id()
        logger = logging.getLogger(f"bmad_mcp.tools.{fn.__name__}")
        logger.info(f"▶ CALL {fn.__name__}({kwargs or args})")
        start = time.time()
        try:
            result = fn(*args, **kwargs)
            elapsed = time.time() - start
            # Inject request_id into result if it's a dict
            if isinstance(result, dict):
                result["_request_id"] = rid
                result["_elapsed_sec"] = round(elapsed, 3)
            logger.info(f"◀ DONE {fn.__name__} ({elapsed:.2f}s)")
            return result
        except Exception as e:
            elapsed = time.time() - start
            logger.error(f"✖ FAIL {fn.__name__} ({elapsed:.2f}s): {e}")
            return {"error": str(e), "_request_id": rid, "_elapsed_sec": round(elapsed, 3)}
    return wrapper
