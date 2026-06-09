from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from bmad_mcp import db as mcp_db
from bmad_mcp.tools.orchestration import bmad_daily_quota_run
from modules.selection_feedback.orchestrator import run_selection_feedback_cycle


def _safe_int(v: Any, default: int) -> int:
    try:
        return int(v)
    except Exception:
        return int(default)


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _now() -> datetime:
    return datetime.now()


def _parse_iso_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except Exception:
        return None


def _is_pid_running(pid: int) -> bool:
    try:
        pid = int(pid)
    except Exception:
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        pass
    try:
        probe = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        output = f"{probe.stdout or ''}\n{probe.stderr or ''}"
        return str(pid) in output and "No tasks are running" not in output
    except Exception:
        return False


def _read_process_commandline(pid: int) -> str:
    try:
        probe = subprocess.run(
            ["wmic", "process", "where", f"ProcessId={int(pid)}", "get", "CommandLine", "/value"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        output = f"{probe.stdout or ''}\n{probe.stderr or ''}"
        for line in output.splitlines():
            line = line.strip()
            if line.startswith("CommandLine="):
                return line.split("=", 1)[1].strip()
    except Exception:
        return ""
    return ""


def _pid_matches_autotrigger(pid: int, expected_script: Path | None = None) -> bool:
    cmdline = _read_process_commandline(pid).lower()
    if not cmdline:
        return False
    needle = str(expected_script or (Path(__file__).resolve().parents[1] / "automation" / "youtube_autotrigger.py")).lower()
    return "youtube_autotrigger.py" in cmdline and (needle in cmdline or "automation\\youtube_autotrigger.py" in cmdline)


def _terminate_pid(pid: int) -> bool:
    try:
        subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"], capture_output=True, text=True, timeout=15)
        return True
    except Exception:
        return False


def _heartbeat_is_fresh(status: dict, ttl_sec: int) -> bool:
    if ttl_sec <= 0:
        return True
    ts = _parse_iso_datetime((status or {}).get("last_heartbeat_at"))
    if ts is None:
        return False
    return (_now() - ts).total_seconds() <= max(1, int(ttl_sec))


class YouTubeAutotrigger:
    def __init__(self, bmad_root: Path | None = None):
        self.bmad_root = Path(bmad_root or r"D:\BMAD")
        cfg_path = self.bmad_root / "config" / "app_config.yaml"
        self.cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}

        settings = (self.cfg.get("settings") or {}) if isinstance(self.cfg, dict) else {}
        auto_cfg = (settings.get("youtube_autotrigger") or {}) if isinstance(settings.get("youtube_autotrigger"), dict) else {}
        source_cfg = (settings.get("source") or {}) if isinstance(settings.get("source"), dict) else {}
        yt_cfg = (self.cfg.get("youtube") or {}) if isinstance(self.cfg.get("youtube"), dict) else {}

        self.enabled = bool(auto_cfg.get("enabled", True))
        self.interval_sec = max(30, _safe_int(auto_cfg.get("interval_sec"), 300))
        self.max_source_to_try = max(1, _safe_int(auto_cfg.get("max_source_to_try"), 20))
        self.max_attempts_per_source = max(1, _safe_int(auto_cfg.get("max_attempts_per_source"), 3))
        self.max_jobs_per_day = max(1, _safe_int(auto_cfg.get("max_jobs_per_day"), 40))
        self.upload_privacy = str(auto_cfg.get("upload_privacy") or yt_cfg.get("privacy_status") or "public")
        self.job_timeout_sec = max(300, _safe_int(auto_cfg.get("job_timeout_sec"), 3600))
        self.target_uploads = max(1, _safe_int(auto_cfg.get("target_uploads"), _safe_int(yt_cfg.get("daily_quota_target"), 5)))
        self.heartbeat_ttl_sec = max(60, _safe_int(auto_cfg.get("heartbeat_ttl_sec"), max(self.interval_sec * 3, 180)))

        channels = auto_cfg.get("channel_ids")
        if not isinstance(channels, list) or not channels:
            channels = source_cfg.get("allowed_channel_ids") or []
        self.channel_ids = [str(c).strip() for c in channels if str(c).strip()]

        runtime_root = self.bmad_root / "runtime" / "youtube"
        self.pid_file = Path(auto_cfg.get("pid_file") or (runtime_root / "youtube_autotrigger.pid"))
        self.state_file = Path(auto_cfg.get("state_file") or (runtime_root / "youtube_autotrigger_state.json"))
        self.status_file = Path(auto_cfg.get("status_file") or (runtime_root / "youtube_autotrigger_status.json"))
        self.instance_lock_file = Path(auto_cfg.get("instance_lock_file") or (runtime_root / "youtube_autotrigger.lock"))
        self.logs_dir = Path(auto_cfg.get("logs_dir") or (self.bmad_root / "runtime" / "logs"))

    def _write_status(self, state: str, **extra: Any) -> None:
        now = _now().isoformat()
        payload = _read_json(self.status_file)
        current_pid = os.getpid()
        previous_pid = _safe_int(payload.get("pid"), 0) if isinstance(payload, dict) else 0
        if previous_pid > 0 and previous_pid != current_pid:
            payload = {}
        payload.update(
            {
                "state": str(state or "UNKNOWN"),
                "pid": current_pid,
                "interval_sec": int(self.interval_sec),
                "heartbeat_ttl_sec": int(self.heartbeat_ttl_sec),
                "last_heartbeat_at": now,
                "updated_at": now,
            }
        )
        if not payload.get("started_at"):
            payload["started_at"] = now
        payload.update(extra)
        _write_json(self.status_file, payload)

    def _acquire_instance_lock(self) -> bool:
        self.instance_lock_file.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(str(self.instance_lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(json.dumps({"pid": os.getpid(), "started_at": _now().isoformat()}))
                return True
            except FileExistsError:
                pid_state = _read_json(self.pid_file)
                pid = _safe_int(pid_state.get("pid"), 0) if isinstance(pid_state, dict) else 0
                if _is_pid_running(pid) and _pid_matches_autotrigger(pid, self.bmad_root / "automation" / "youtube_autotrigger.py"):
                    return False
                try:
                    self.instance_lock_file.unlink()
                except Exception:
                    return False
            except Exception:
                return False
        return False

    def _ensure_single_instance(self) -> bool:
        if not self._acquire_instance_lock():
            self._write_status("ALREADY_RUNNING")
            print("[youtube-autotrigger] already running (lock active)")
            return False
        state = _read_json(self.pid_file)
        pid = _safe_int(state.get("pid"), 0) if isinstance(state, dict) else 0
        if pid > 0 and _is_pid_running(pid) and _pid_matches_autotrigger(pid, self.bmad_root / "automation" / "youtube_autotrigger.py"):
            try:
                self.instance_lock_file.unlink(missing_ok=True)
            except Exception:
                pass
            try:
                self._write_status("ALREADY_RUNNING", existing_pid=pid)
                print(f"[youtube-autotrigger] already running (pid={pid})")
                return False
            except Exception:
                pass
        _write_json(self.pid_file, {"pid": os.getpid(), "started_at": _now().isoformat()})
        self._write_status("STARTING")
        return True

    def _cleanup_pid(self):
        try:
            if self.pid_file.exists():
                self.pid_file.unlink()
        except Exception:
            pass
        try:
            if self.instance_lock_file.exists():
                self.instance_lock_file.unlink()
        except Exception:
            pass

    def _pick_channel_round_robin(self) -> str:
        if not self.channel_ids:
            return ""
        state = _read_json(self.state_file)
        idx = _safe_int(state.get("idx"), 0)
        ch = self.channel_ids[idx % len(self.channel_ids)]
        state["idx"] = (idx + 1) % len(self.channel_ids)
        state["updated_at"] = datetime.now().isoformat()
        _write_json(self.state_file, state)
        return ch

    def run_once(self):
        if not self.enabled:
            self._write_status("DISABLED")
            print("[youtube-autotrigger] disabled")
            return

        channel_id = self._pick_channel_round_robin()
        self._write_status("RUNNING_CYCLE", last_cycle_started_at=_now().isoformat(), channel_id=channel_id or "")
        result = bmad_daily_quota_run(
            target_uploads=self.target_uploads,
            source_channel_id=channel_id,
            max_source_to_try=self.max_source_to_try,
            max_attempts_per_source=self.max_attempts_per_source,
            max_jobs_per_day=self.max_jobs_per_day,
            upload_privacy=self.upload_privacy,
            job_timeout_sec=self.job_timeout_sec,
            dry_run=False,
        )
        result_message = str(result.get("message") or "").strip()
        result_error = str(result.get("error") or "").strip()
        pending_uploads = result.get("pending_uploads") or {}
        pending_inventory = result.get("pending_upload_inventory") or {}
        try:
            feedback_result = run_selection_feedback_cycle(config=self.cfg, db_module=mcp_db)
        except Exception as e:
            feedback_result = {"error": str(e)}
        self._write_status(
            "IDLE",
            channel_id=channel_id or "",
            last_cycle_started_at=_read_json(self.status_file).get("last_cycle_started_at"),
            last_cycle_finished_at=_now().isoformat(),
            last_result={
                "target": result.get("target"),
                "uploaded": result.get("uploaded"),
                "jobs_submitted": result.get("jobs_submitted"),
                "tried_sources": result.get("tried_sources"),
                "message": result_message,
                "error": result_error,
                "pending_stopped_status": pending_uploads.get("stopped_status"),
                "pending_stopped_reason": pending_uploads.get("stopped_reason"),
                "pending_inventory": pending_inventory,
                "selection_feedback": feedback_result,
            },
        )

        print(
            "[youtube-autotrigger] "
            f"channel={channel_id or '-'} target={result.get('target')} uploaded={result.get('uploaded')} "
            f"jobs_submitted={result.get('jobs_submitted')} tried={result.get('tried_sources')} "
            f"message={result_message or '-'} error={result_error or '-'} "
            f"stop={pending_uploads.get('stopped_status') or '-'} reason={pending_uploads.get('stopped_reason') or '-'} "
            f"queued={pending_inventory.get('queued') if isinstance(pending_inventory, dict) else '-'}"
        )

    def run_forever(self, interval_sec: int | None = None) -> int:
        if not self._ensure_single_instance():
            return 0
        sec = self.interval_sec if interval_sec is None else max(30, int(interval_sec))
        try:
            self._write_status("RUNNING", loop_interval_sec=sec)
            print(f"[youtube-autotrigger] started interval={sec}s")
            while True:
                try:
                    self.run_once()
                except Exception as e:
                    self._write_status("ERROR", last_error=str(e), last_cycle_finished_at=_now().isoformat())
                    print(f"[youtube-autotrigger] cycle error: {e}")
                time.sleep(sec)
        finally:
            self._write_status("STOPPED", stopped_at=_now().isoformat())
            self._cleanup_pid()


def ensure_autotrigger_running(bmad_root: Path | None = None) -> dict:
    runner = YouTubeAutotrigger(bmad_root=bmad_root)
    if not runner.enabled:
        runner._write_status("DISABLED")
        return {"started": False, "status": "disabled"}

    state = _read_json(runner.pid_file)
    pid = _safe_int(state.get("pid"), 0) if isinstance(state, dict) else 0
    expected_script = runner.bmad_root / "automation" / "youtube_autotrigger.py"
    if _is_pid_running(pid) and _pid_matches_autotrigger(pid, expected_script):
        status = _read_json(runner.status_file)
        if _heartbeat_is_fresh(status, runner.heartbeat_ttl_sec):
            return {"started": False, "status": "already_running", "pid": pid}
        _terminate_pid(pid)
        time.sleep(1.0)

    script_path = expected_script
    if not script_path.exists():
        script_path = Path(__file__).resolve()

    runner.logs_dir.mkdir(parents=True, exist_ok=True)
    out_log = runner.logs_dir / "youtube_autotrigger.log.out.log"
    err_log = runner.logs_dir / "youtube_autotrigger.log.err.log"
    args = [sys.executable, "-u", str(script_path)]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    with open(out_log, "a", encoding="utf-8") as out_f, open(err_log, "a", encoding="utf-8") as err_f:
        proc = subprocess.Popen(
            args,
            cwd=str(runner.bmad_root),
            stdout=out_f,
            stderr=err_f,
            creationflags=creationflags,
            start_new_session=(os.name != "nt"),
        )

    runner._write_status("LAUNCHING", launched_pid=getattr(proc, "pid", 0), launcher=str(script_path))
    return {"started": True, "status": "launched", "pid": getattr(proc, "pid", 0)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BMAD YouTube auto-trigger")
    parser.add_argument("--once", action="store_true", help="Run one cycle and exit")
    parser.add_argument("--interval-sec", type=int, default=None, help="Polling interval (default: use config)")
    args = parser.parse_args(argv)

    runner = YouTubeAutotrigger()
    if args.once:
        if not runner._ensure_single_instance():
            return 0
        try:
            runner.run_once()
            return 0
        finally:
            runner._cleanup_pid()
    return runner.run_forever(interval_sec=args.interval_sec)


if __name__ == "__main__":
    raise SystemExit(main())
