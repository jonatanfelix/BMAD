from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None


def _safe_int(v: Any, default: int) -> int:
    try:
        return int(v)
    except Exception:
        return int(default)


def _safe_float(v: Any, default: float) -> float:
    try:
        return float(v)
    except Exception:
        return float(default)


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


@dataclass
class ScheduleResult:
    allowed: bool
    reason: str
    slot_index: int | None = None
    next_window_start: str | None = None
    next_window_end: str | None = None


class TikTokAutotrigger:
    """BMAD-native TikTok autotrigger coordinator.

    This centralizes state/history/pid under BMAD runtime while keeping uploader
    invocation configurable via app_config.
    """

    def __init__(self, bmad_root: Path | None = None):
        self.bmad_root = Path(bmad_root or r"D:\BMAD")
        self.cfg_path = self.bmad_root / "config" / "app_config.yaml"
        self.cfg = yaml.safe_load(self.cfg_path.read_text(encoding="utf-8")) if self.cfg_path.exists() else {}

        settings = (self.cfg.get("settings") or {}) if isinstance(self.cfg, dict) else {}
        self.tg_cfg = (settings.get("tiktok_autotrigger") or {}) if isinstance(settings.get("tiktok_autotrigger"), dict) else {}

        runtime_root = self.bmad_root / "runtime" / "tiktok"
        self.pid_file = Path(self.tg_cfg.get("pid_file") or (runtime_root / "tiktok_autotrigger.pid"))
        self.state_file = Path(self.tg_cfg.get("state_file") or (runtime_root / "tiktok_autotrigger_state.json"))
        self.history_file = Path(self.tg_cfg.get("history_file") or (runtime_root / "tiktok_uploaded_history.json"))

        uploader = (self.tg_cfg.get("uploader") or {}) if isinstance(self.tg_cfg.get("uploader"), dict) else {}
        self.uploader_root = Path(uploader.get("root") or r"D:\opencrawl\video-uploader")
        self.upload_script = Path(uploader.get("script") or (self.uploader_root / "scripts" / "upload_video.py"))
        self.python_exec = str(uploader.get("python") or sys.executable)

        accounts = (self.tg_cfg.get("accounts") or {}) if isinstance(self.tg_cfg.get("accounts"), dict) else {}
        self.account_default = Path(accounts.get("default") or (self.uploader_root / "scripts" / "tk_uploader" / "tiktok_account.json"))
        self.account_slot2 = Path(accounts.get("slot2") or (self.uploader_root / "scripts" / "tk_uploader" / "tiktok_account_1.json"))

        sch = (self.tg_cfg.get("schedule") or {}) if isinstance(self.tg_cfg.get("schedule"), dict) else {}
        self.schedule = {
            "enabled": bool(sch.get("enabled", True)),
            "timezone": str(sch.get("timezone") or "Asia/Jakarta"),
            "first_slot_time": str(sch.get("first_slot_time") or "08:37"),
            "interval_min": _safe_int(sch.get("interval_min"), 360),
            "slots_count": max(1, _safe_int(sch.get("slots_count"), 2)),
            "window_before_min": _safe_int(sch.get("window_before_min"), 15),
            "window_after_min": _safe_int(sch.get("window_after_min"), 15),
            "first_window_backward_disabled": bool(sch.get("first_window_backward_disabled", True)),
            "attempt_cooldown_sec": _safe_int(sch.get("attempt_cooldown_sec"), 300),
        }

        source_cfg = (settings.get("source") or {}) if isinstance(settings.get("source"), dict) else {}
        self.allowed_channel_ids = set(str(x).strip() for x in (self.tg_cfg.get("allowed_channel_ids") or source_cfg.get("allowed_channel_ids") or []) if str(x).strip())
        self.min_duration_sec = _safe_int(self.tg_cfg.get("min_duration_sec"), _safe_int(source_cfg.get("min_duration_sec"), 0))
        self.prefer_intro = bool(self.tg_cfg.get("prefer_intro", True))

    def _tz_now(self) -> datetime:
        if ZoneInfo is None:
            return datetime.now()
        try:
            return datetime.now(ZoneInfo(self.schedule["timezone"]))
        except Exception:
            return datetime.now()

    @staticmethod
    def _parse_hhmm(v: str) -> tuple[int, int]:
        hh, mm = str(v or "").strip().split(":", 1)
        return int(hh), int(mm)

    def _day_key(self, now: datetime) -> str:
        return now.strftime("%Y-%m-%d")

    def _used_slots_today(self, now: datetime) -> set[int]:
        state = _read_json(self.state_file)
        entry = state.get(self._day_key(now), {})
        used = entry.get("used", []) if isinstance(entry, dict) else []
        return {int(x) for x in used if str(x).isdigit()}

    def _mark_slot_attempt(self, slot_index: int) -> None:
        now = self._tz_now()
        state = _read_json(self.state_file)
        key = self._day_key(now)
        entry = state.get(key, {}) if isinstance(state.get(key, {}), dict) else {}
        used_raw = entry.get("used", []) if isinstance(entry, dict) else []
        used = {int(x) for x in used_raw if str(x).isdigit()}
        used.add(int(slot_index))
        entry["used"] = sorted(used)
        entry[str(slot_index)] = time.time()
        state[key] = entry
        keep = sorted(state.keys())[-7:]
        _write_json(self.state_file, {k: state[k] for k in keep})

    def _slot_attempt_too_soon(self, slot_index: int) -> bool:
        now = time.time()
        day = self._tz_now().strftime("%Y-%m-%d")
        state = _read_json(self.state_file)
        entry = state.get(day, {}) if isinstance(state.get(day, {}), dict) else {}
        last_ts = _safe_float(entry.get(str(slot_index), 0), 0.0)
        return (now - last_ts) < self.schedule["attempt_cooldown_sec"]

    def check_upload_window(self) -> ScheduleResult:
        if not self.schedule["enabled"]:
            return ScheduleResult(True, "schedule disabled")

        now = self._tz_now()
        used = self._used_slots_today(now)
        hh, mm = self._parse_hhmm(self.schedule["first_slot_time"])
        base = now.replace(hour=hh, minute=mm, second=0, microsecond=0)

        for idx in range(1, int(self.schedule["slots_count"]) + 1):
            center = base + timedelta(minutes=(idx - 1) * int(self.schedule["interval_min"]))
            before = 0 if idx == 1 and self.schedule["first_window_backward_disabled"] else int(self.schedule["window_before_min"])
            start = center - timedelta(minutes=before)
            end = center + timedelta(minutes=int(self.schedule["window_after_min"]))

            if idx in used:
                continue
            if start <= now <= end:
                return ScheduleResult(True, "inside upload window", slot_index=idx)
            if now < start:
                return ScheduleResult(False, "outside upload window", slot_index=idx, next_window_start=start.isoformat(), next_window_end=end.isoformat())

        return ScheduleResult(False, "all windows closed or already used for today")

    def _job_info(self, job_dir: Path) -> dict:
        p = job_dir / "info.json"
        if not p.exists():
            return {}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _candidate_videos(self, job_dir: Path) -> list[Path]:
        patterns = ["output_vertical_*_intro.mp4", "output_vertical_*.mp4"] if self.prefer_intro else ["output_vertical_*.mp4", "output_vertical_*_intro.mp4"]
        out: list[Path] = []
        for pat in patterns:
            out.extend(sorted(job_dir.glob(pat)))
        seen = set()
        uniq = []
        for p in out:
            k = str(p.resolve())
            if k in seen:
                continue
            seen.add(k)
            uniq.append(p)
        return uniq

    def _already_uploaded(self, video_path: Path) -> bool:
        h = _read_json(self.history_file)
        videos = h.get("videos", {}) if isinstance(h, dict) else {}
        return str(video_path.resolve()) in videos

    def _already_uploaded_source(self, source_id: str) -> bool:
        if not source_id:
            return False
        h = _read_json(self.history_file)
        videos = h.get("videos", {}) if isinstance(h, dict) else {}
        for meta in videos.values():
            if isinstance(meta, dict) and str(meta.get("source_id") or "").strip() == source_id:
                return True
        return False

    def _mark_uploaded(self, video_path: Path, slot_index: int, output: str, source_id: str, account_file: Path) -> None:
        data = _read_json(self.history_file)
        videos = data.get("videos", {}) if isinstance(data, dict) else {}
        key = str(video_path.resolve())
        m = re.search(r"video_id:\s*(\d+)", output or "")
        videos[key] = {
            "uploaded_at": datetime.now().isoformat(),
            "slot_index": int(slot_index),
            "video_id": m.group(1) if m else "",
            "source_id": source_id,
            "account_file": account_file.name,
        }
        data["videos"] = videos
        _write_json(self.history_file, data)

    def _pick_candidate(self) -> tuple[Path | None, str]:
        jobs_root = self.bmad_root / "runtime" / "jobs"
        if not jobs_root.exists():
            return None, ""

        job_dirs = [p for p in jobs_root.iterdir() if p.is_dir() and p.name.startswith("job_")]
        job_dirs.sort(key=lambda p: p.stat().st_mtime, reverse=True)

        for job_dir in job_dirs:
            info = self._job_info(job_dir)
            channel_id = str(info.get("channel_id") or "").strip()
            duration = _safe_int(info.get("duration"), 0)
            source_id = str(info.get("id") or "").strip()

            if self.allowed_channel_ids and channel_id not in self.allowed_channel_ids:
                continue
            if self.min_duration_sec > 0 and duration < self.min_duration_sec:
                continue
            if source_id and self._already_uploaded_source(source_id):
                continue

            for video_path in self._candidate_videos(job_dir):
                if self._already_uploaded(video_path):
                    continue
                return video_path, source_id
        return None, ""

    def _account_file_for_slot(self, slot_index: int) -> Path:
        if int(slot_index) == 2 and self.account_slot2.exists():
            return self.account_slot2
        return self.account_default

    def _ensure_single_instance(self) -> bool:
        state = _read_json(self.pid_file)
        pid = _safe_int(state.get("pid"), 0) if isinstance(state, dict) else 0
        if pid > 0:
            try:
                os.kill(pid, 0)
                print(f"[tiktok-autotrigger] already running (pid={pid})")
                return False
            except Exception:
                pass
        _write_json(self.pid_file, {"pid": os.getpid(), "started_at": datetime.now().isoformat()})
        return True

    def _cleanup_pid(self):
        try:
            if self.pid_file.exists():
                self.pid_file.unlink()
        except Exception:
            pass

    def run_once(self) -> None:
        schedule = self.check_upload_window()
        if not schedule.allowed:
            print(f"[tiktok-autotrigger] window closed: {schedule.reason}")
            return

        slot_index = int(schedule.slot_index or 0)
        if slot_index <= 0:
            print("[tiktok-autotrigger] invalid slot index")
            return

        if self._slot_attempt_too_soon(slot_index):
            return

        video_path, source_id = self._pick_candidate()
        if video_path is None:
            self._mark_slot_attempt(slot_index)
            print("[tiktok-autotrigger] no eligible candidate found")
            return

        account_file = self._account_file_for_slot(slot_index)
        if not account_file.exists():
            self._mark_slot_attempt(slot_index)
            print(f"[tiktok-autotrigger] account file missing: {account_file}")
            return

        cmd = [
            self.python_exec,
            str(self.upload_script),
            "--platform", "tiktok",
            "--post-mode", "publish",
            "--title", "auto",
            "--video", str(video_path),
            "--tags", "auto",
            "--account", str(account_file),
            "--publish-date", "0",
            "--is-ai-content", "false",
        ]

        print(f"[tiktok-autotrigger] slot={slot_index} account={account_file.name} uploading: {video_path}")
        result = subprocess.run(
            cmd,
            cwd=str(self.uploader_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60 * 45,
        )

        self._mark_slot_attempt(slot_index)
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        if result.returncode == 0:
            self._mark_uploaded(video_path, slot_index, output, source_id, account_file)
            print(f"[tiktok-autotrigger] upload success slot={slot_index} account={account_file.name}")
        else:
            print(f"[tiktok-autotrigger] upload failed slot={slot_index} account={account_file.name} rc={result.returncode}")
            print(output[-2000:])

    def run_forever(self, interval_sec: int = 60) -> int:
        if not self._ensure_single_instance():
            return 0
        try:
            print(f"[tiktok-autotrigger] started interval={interval_sec}s")
            while True:
                try:
                    self.run_once()
                except Exception as exc:
                    print(f"[tiktok-autotrigger] cycle error: {exc}")
                time.sleep(max(15, int(interval_sec)))
        finally:
            self._cleanup_pid()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BMAD TikTok auto-trigger")
    parser.add_argument("--once", action="store_true", help="Run one cycle and exit")
    parser.add_argument("--interval-sec", type=int, default=60, help="Polling interval")
    args = parser.parse_args(argv)

    runner = TikTokAutotrigger()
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
