from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv


BMAD_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = BMAD_ROOT / "runtime"
LOGS_DIR = RUNTIME_DIR / "logs"
QUEUE_FILE = RUNTIME_DIR / "queue.txt"
WORKER_LOG = LOGS_DIR / "worker.log.out.log"
WORKER_ERR_LOG = LOGS_DIR / "worker.log.err.log"
WATCHDOG_STATE = RUNTIME_DIR / "worker_watchdog_state.json"
RUNNER_SCRIPT = BMAD_ROOT / "runner.py"
YOUTUBE_AUTOTRIGGER_SCRIPT = BMAD_ROOT / "automation" / "youtube_autotrigger.py"
YOUTUBE_AUTOTRIGGER_PID = RUNTIME_DIR / "youtube" / "youtube_autotrigger.pid"
YOUTUBE_AUTOTRIGGER_STATUS = RUNTIME_DIR / "youtube" / "youtube_autotrigger_status.json"
YOUTUBE_AUTOTRIGGER_LOCK = RUNTIME_DIR / "youtube" / "youtube_autotrigger.lock"
APP_CONFIG = BMAD_ROOT / "config" / "app_config.yaml"


def _setup_logger() -> logging.Logger:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("worker_watchdog")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    fh = logging.FileHandler(LOGS_DIR / "worker_watchdog.log.out.log", encoding="utf-8")
    fmt = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(sh)
    return logger


LOGGER = _setup_logger()


def _load_cfg() -> dict:
    try:
        import yaml

        raw = yaml.safe_load(APP_CONFIG.read_text(encoding="utf-8")) or {}
        return (((raw.get("settings") or {}).get("worker_watchdog") or {})) if isinstance(raw, dict) else {}
    except Exception as e:
        LOGGER.warning(f"Failed loading watchdog config, using defaults: {e}")
        return {}


def _count_queue_items() -> int:
    if not QUEUE_FILE.exists():
        return 0
    try:
        n = 0
        for line in QUEUE_FILE.read_text(encoding="utf-8").splitlines():
            t = line.strip()
            if t and not t.startswith("#"):
                n += 1
        return n
    except Exception:
        return 0


def _extract_last_processing_job() -> tuple[str, float]:
    if not WORKER_LOG.exists():
        return "", 0.0
    try:
        lines = WORKER_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()
    except Exception:
        return "", 0.0
    job_id = ""
    for line in reversed(lines):
        if "--- 🚀 Processing " in line:
            # format: --- 🚀 Processing job_xxx ---
            try:
                mid = line.split("Processing", 1)[1]
                mid = mid.split("---", 1)[0].strip()
                if mid:
                    job_id = mid
                    break
            except Exception:
                continue
    try:
        ts = WORKER_LOG.stat().st_mtime
    except Exception:
        ts = 0.0
    return job_id, ts


def _safe_mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except Exception:
        return 0.0


def _job_activity_mtime(job_id: str) -> float:
    if not job_id:
        return 0.0
    job_dir = RUNTIME_DIR / "jobs" / job_id
    if not job_dir.exists():
        return 0.0
    return max(
        _safe_mtime(job_dir / "state.json"),
        _safe_mtime(job_dir / "job.log"),
    )


def _latest_activity_mtime(job_id: str) -> float:
    return max(
        _safe_mtime(WORKER_LOG),
        _safe_mtime(WORKER_ERR_LOG),
        _job_activity_mtime(job_id),
    )


def _read_job_status(job_id: str) -> str:
    if not job_id:
        return ""
    p = RUNTIME_DIR / "jobs" / job_id / "state.json"
    if not p.exists():
        return ""
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
        return str((obj or {}).get("status") or "").strip().upper()
    except Exception:
        return ""


def _terminal_status(s: str) -> bool:
    return s in {"DONE", "FAILED", "REJECTED", "CANCELLED", "TIMEOUT", "COMPLETED"}


def _find_runner_pids() -> list[int]:
    try:
        p = subprocess.run(
            ["wmic", "process", "where", "name='python.exe' and CommandLine like '%runner.py%'", "get", "ProcessId", "/value"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        out = ((p.stdout or "") + "\n" + (p.stderr or "")).splitlines()
        vals: list[int] = []
        for line in out:
            t = line.strip()
            if not t:
                continue
            if t.startswith("ProcessId="):
                v = t.split("=", 1)[1].strip()
                if v.isdigit():
                    vals.append(int(v))
        return vals
    except Exception:
        return []


def _restart_runner() -> tuple[bool, str]:
    try:
        for pid in _find_runner_pids():
            try:
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, text=True, timeout=10)
            except Exception:
                pass

        time.sleep(0.5)
        out_path = LOGS_DIR / "worker.log.out.log"
        err_path = LOGS_DIR / "worker.log.err.log"
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        out_f = open(out_path, "a", encoding="utf-8")
        err_f = open(err_path, "a", encoding="utf-8")
        subprocess.Popen(
            [sys.executable, "-u", str(RUNNER_SCRIPT)],
            cwd=str(BMAD_ROOT),
            stdout=out_f,
            stderr=err_f,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True, "runner restarted"
    except Exception as e:
        return False, str(e)


def _notify(msg: str) -> None:
    try:
        load_dotenv(BMAD_ROOT / ".env", override=False)
        from modules.telegram_notifier import send_message
        import yaml

        cfg = yaml.safe_load(APP_CONFIG.read_text(encoding="utf-8")) or {}
        tcfg = ((((cfg.get("settings") or {}).get("hardware_monitor") or {}).get("telegram") or {}) if isinstance(cfg, dict) else {})
        enabled = bool(tcfg.get("enabled", True))
        token = str(tcfg.get("bot_token") or os.getenv("TELEGRAM_BOT_TOKEN") or "")
        chat_id = str(tcfg.get("chat_id") or os.getenv("TELEGRAM_CHAT_ID") or "")
        if enabled and token and chat_id:
            send_message(token, chat_id, msg)
    except Exception:
        pass


def _load_state() -> dict:
    if not WATCHDOG_STATE.exists():
        return {}
    try:
        return json.loads(WATCHDOG_STATE.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _parse_iso_ts(value: str) -> float:
    try:
        return datetime.fromisoformat(str(value or "").strip()).timestamp()
    except Exception:
        return 0.0


def _find_python_pids_by_needle(needle: str) -> list[int]:
    try:
        p = subprocess.run(
            ["wmic", "process", "where", f"name='python.exe' and CommandLine like '%{needle}%'", "get", "ProcessId", "/value"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        vals: list[int] = []
        for line in ((p.stdout or "") + "\n" + (p.stderr or "")).splitlines():
            t = line.strip()
            if t.startswith("ProcessId="):
                v = t.split("=", 1)[1].strip()
                if v.isdigit():
                    vals.append(int(v))
        return vals
    except Exception:
        return []


def _find_youtube_autotrigger_pids() -> list[int]:
    return _find_python_pids_by_needle("youtube_autotrigger.py")


def _kill_pids(pids: list[int]) -> None:
    for pid in pids:
        try:
            subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"], capture_output=True, text=True, timeout=10)
        except Exception:
            pass


def _clear_youtube_autotrigger_runtime_files() -> None:
    for path in (YOUTUBE_AUTOTRIGGER_PID, YOUTUBE_AUTOTRIGGER_LOCK):
        try:
            if path.exists():
                path.unlink()
        except Exception:
            pass


def _release_youtube_daily_lock() -> None:
    try:
        from bmad_mcp import db

        today = datetime.now().strftime("%Y-%m-%d")
        db.release_lock(f"daily_run_{today}")
    except Exception:
        pass


def _restart_youtube_autotrigger(reason: str) -> tuple[bool, str]:
    try:
        _kill_pids(_find_youtube_autotrigger_pids())
        time.sleep(0.5)
        _clear_youtube_autotrigger_runtime_files()
        _release_youtube_daily_lock()
        from modules.youtube_autotrigger import ensure_autotrigger_running

        result = ensure_autotrigger_running(BMAD_ROOT)
        return True, f"reason={reason} result={result}"
    except Exception as e:
        return False, str(e)


def _check_youtube_autotrigger_health(now: float, state: dict, cfg: dict) -> tuple[bool, str]:
    try:
        import yaml

        raw = yaml.safe_load(APP_CONFIG.read_text(encoding="utf-8")) or {}
        ycfg = (((raw.get("settings") or {}).get("youtube_autotrigger") or {}) if isinstance(raw, dict) else {})
    except Exception:
        ycfg = {}

    enabled = bool(ycfg.get("enabled", True))
    if not enabled:
        return False, ""

    ttl_sec = int(ycfg.get("heartbeat_ttl_sec") or 180)
    cycle_stale_sec = int(ycfg.get("cycle_stale_sec") or max(ttl_sec * 4, 900))
    restart_cooldown_sec = int(ycfg.get("restart_cooldown_sec") or 300)
    last_restart = float(state.get("last_youtube_restart_ts") or 0.0)

    pids = _find_youtube_autotrigger_pids()
    status = _read_json(YOUTUBE_AUTOTRIGGER_STATUS)
    heartbeat_ts = _parse_iso_ts(status.get("last_heartbeat_at"))
    cycle_ts = _parse_iso_ts(status.get("last_cycle_started_at"))
    current_state = str(status.get("state") or "").strip().upper()

    reason = ""
    if not pids:
        reason = "youtube_autotrigger_missing"
    elif heartbeat_ts <= 0 or (now - heartbeat_ts) > ttl_sec:
        reason = f"youtube_autotrigger_stale_heartbeat_{int(now - heartbeat_ts) if heartbeat_ts > 0 else -1}s"
    elif current_state == "RUNNING_CYCLE" and cycle_ts > 0 and (now - cycle_ts) > cycle_stale_sec:
        reason = f"youtube_autotrigger_stuck_cycle_{int(now - cycle_ts)}s"

    if reason and (now - last_restart) >= restart_cooldown_sec:
        return True, reason
    return False, ""


def _save_state(obj: dict) -> None:
    try:
        WATCHDOG_STATE.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def main() -> None:
    cfg = _load_cfg()
    interval_sec = int(cfg.get("interval_sec") or 60)
    stale_sec = int(cfg.get("stale_sec") or 300)
    active_job_stale_sec = int(cfg.get("active_job_stale_sec") or max(stale_sec * 6, 1800))
    restart_cooldown_sec = int(cfg.get("restart_cooldown_sec") or 600)
    enabled = bool(cfg.get("enabled", True))

    LOGGER.info("worker_watchdog started")
    if not enabled:
        LOGGER.info("worker_watchdog disabled by config")
        return

    while True:
        try:
            queue_count = _count_queue_items()
            runner_pids = _find_runner_pids()
            last_job, worker_log_mtime = _extract_last_processing_job()
            job_status = _read_job_status(last_job)
            now = time.time()

            state = _load_state()
            last_restart = float(state.get("last_restart_ts") or 0.0)

            should_restart = False
            reason = ""

            if queue_count > 0:
                if not runner_pids:
                    should_restart = True
                    reason = "runner_process_missing"
                else:
                    last_activity = _latest_activity_mtime(last_job)
                    idle_for = now - float(last_activity or worker_log_mtime or 0.0)

                    # Treat the most recent job as active work until it has been
                    # idle for a much longer threshold. Top-level job status can
                    # be temporarily stale or misleading while clip-level stages
                    # are still processing.
                    if last_job:
                        if idle_for >= active_job_stale_sec:
                            should_restart = True
                            reason = f"active_job_stuck_idle_{int(idle_for)}s"
                    elif idle_for >= stale_sec:
                        should_restart = True
                        reason = f"queue_stuck_idle_{int(idle_for)}s"

            if should_restart and (now - last_restart) >= restart_cooldown_sec:
                ok, detail = _restart_runner()
                LOGGER.warning(f"auto-restart worker: reason={reason} ok={ok} detail={detail}")
                _notify(f"[WATCHDOG] worker auto-restart\nreason={reason}\nqueue={queue_count}\nok={ok}")
                state["last_restart_ts"] = now
                state["last_reason"] = reason
                _save_state(state)

            yt_should_restart, yt_reason = _check_youtube_autotrigger_health(now, state, cfg)
            if yt_should_restart:
                ok, detail = _restart_youtube_autotrigger(yt_reason)
                LOGGER.warning(f"auto-restart youtube_autotrigger: reason={yt_reason} ok={ok} detail={detail}")
                _notify(f"[WATCHDOG] youtube_autotrigger auto-restart\nreason={yt_reason}\nok={ok}")
                state["last_youtube_restart_ts"] = now
                state["last_youtube_reason"] = yt_reason
                _save_state(state)

            time.sleep(max(10, interval_sec))
        except KeyboardInterrupt:
            LOGGER.info("worker_watchdog stopped")
            break
        except Exception as e:
            LOGGER.error(f"watchdog loop error: {e}")
            time.sleep(max(10, interval_sec))


if __name__ == "__main__":
    main()
