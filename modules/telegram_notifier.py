from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import requests


def _resolve_env_value(value: Any) -> str:
    s = str(value or "").strip()
    if s.startswith("${") and s.endswith("}"):
        key = s[2:-1].strip()
        return str(os.environ.get(key, "")).strip()
    return s


def _base_url(token: str) -> str:
    return f"https://api.telegram.org/bot{token}"


def send_message(token: str, chat_id: str, text: str, timeout_sec: int = 8, retries: int = 2) -> bool:
    token = _resolve_env_value(token)
    chat_id = _resolve_env_value(chat_id)
    if not token or not chat_id:
        return False

    url = f"{_base_url(token)}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": str(text or "")[:4000],
        "disable_web_page_preview": True,
    }

    attempts = max(1, int(retries) + 1)
    for _ in range(attempts):
        try:
            r = requests.post(url, data=payload, timeout=float(timeout_sec))
            if r.status_code == 200:
                return True
        except Exception:
            pass
    return False


def send_document(
    token: str,
    chat_id: str,
    file_path: str | Path,
    caption: str = "",
    timeout_sec: int = 15,
    retries: int = 1,
) -> bool:
    token = _resolve_env_value(token)
    chat_id = _resolve_env_value(chat_id)
    if not token or not chat_id:
        return False

    p = Path(file_path)
    if not p.exists() or not p.is_file():
        return False

    url = f"{_base_url(token)}/sendDocument"
    data = {"chat_id": chat_id, "caption": str(caption or "")[:900]}

    attempts = max(1, int(retries) + 1)
    for _ in range(attempts):
        try:
            with p.open("rb") as f:
                files = {"document": (p.name, f, "application/octet-stream")}
                r = requests.post(url, data=data, files=files, timeout=float(timeout_sec))
                if r.status_code == 200:
                    return True
        except Exception:
            pass
    return False
