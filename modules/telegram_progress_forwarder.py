from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

import yaml

from modules.telegram_notifier import send_message


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class TelegramProgressForwarder:
    def __init__(self, bmad_root: Path | str | None = None):
        self.bmad_root = Path(bmad_root) if bmad_root else Path(__file__).resolve().parents[1]
        self.config_path = self.bmad_root / "config" / "app_config.yaml"
        self.runtime_dir = self.bmad_root / "runtime"
        self.state_file = self.runtime_dir / "telegram_progress_state.json"
        self.status_file = self.runtime_dir / "telegram_progress_status.json"

        raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) if self.config_path.exists() else {}
        cfg = (((raw or {}).get("settings") or {}).get("telegram_progress") or {}) if isinstance(raw, dict) else {}

        self.enabled = bool(cfg.get("enabled", False))
        self.bot_token = str(cfg.get("bot_token") or "").strip()
        self.chat_id = str(cfg.get("chat_id") or "").strip()
        self.interval_sec = max(1, int(cfg.get("interval_sec") or 1))
        self.max_lines_per_message = max(1, int(cfg.get("max_lines_per_message") or 8))
        self.start_at_end = bool(cfg.get("start_at_end", False))

        files = cfg.get("files") if isinstance(cfg.get("files"), list) else []
        if not files:
            files = [
                "runtime/logs/worker.log.out.log",
                "runtime/logs/worker.log.err.log",
                "runtime/logs/youtube_autotrigger.log.out.log",
                "runtime/logs/youtube_autotrigger.log.err.log",
            ]
        self.files = [self._resolve_path(p) for p in files]

    def _resolve_path(self, value: str | Path) -> Path:
        p = Path(value)
        return p if p.is_absolute() else self.bmad_root / p

    def _chunk_lines(self, file_path: Path, lines: list[str]) -> list[str]:
        chunks = []
        batch = []
        for line in lines:
            batch.append(line)
            if len(batch) >= self.max_lines_per_message:
                chunks.append(batch)
                batch = []
        if batch:
            chunks.append(batch)
        return [f"[{file_path.name}]\n" + "\n".join(chunk) for chunk in chunks]

    def _write_status(self, **extra: Any) -> None:
        payload = {
            "enabled": self.enabled,
            "pid": __import__("os").getpid(),
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "files": [str(p) for p in self.files],
        }
        payload.update(extra)
        _write_json(self.status_file, payload)

    def forward_once(self, send_func: Callable[..., bool] = send_message) -> dict:
        if not self.enabled or not self.bot_token or not self.chat_id:
            self._write_status(state="DISABLED")
            return {"sent_messages": 0, "state": "DISABLED"}

        state = _read_json(self.state_file)
        files_state = state.get("files") if isinstance(state.get("files"), dict) else {}
        sent_messages = 0

        for file_path in self.files:
            if not file_path.exists() or not file_path.is_file():
                continue
            key = str(file_path)
            previous = files_state.get(key) if isinstance(files_state.get(key), dict) else {}
            offset = int(previous.get("offset") or 0)
            size = file_path.stat().st_size
            mtime = float(file_path.stat().st_mtime)
            if not previous and self.start_at_end:
                files_state[key] = {"offset": size, "size": size, "mtime": mtime}
                continue
            if size < offset or (size == offset and float(previous.get("mtime") or 0.0) != mtime):
                offset = 0

            with file_path.open("r", encoding="utf-8", errors="ignore") as handle:
                handle.seek(offset)
                new_lines = [line.rstrip() for line in handle.readlines() if line.rstrip()]
                new_offset = handle.tell()

            if new_lines:
                for message in self._chunk_lines(file_path, new_lines):
                    if send_func(self.bot_token, self.chat_id, message, timeout_sec=10, retries=1):
                        sent_messages += 1

            files_state[key] = {"offset": new_offset, "size": size, "mtime": mtime}

        state["files"] = files_state
        _write_json(self.state_file, state)
        self._write_status(state="RUNNING", sent_messages=sent_messages)
        return {"sent_messages": sent_messages, "state": "RUNNING"}

    def run_forever(self) -> int:
        self._write_status(state="STARTING")
        while True:
            try:
                self.forward_once()
            except KeyboardInterrupt:
                self._write_status(state="STOPPED")
                return 0
            except Exception as e:
                self._write_status(state="ERROR", error=str(e))
            time.sleep(self.interval_sec)
