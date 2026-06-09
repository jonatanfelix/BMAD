import json
import re
import subprocess
from pathlib import Path


def probe_video_height(path: Path) -> int:
    """Best-effort video height via ffprobe/ffmpeg. Returns 0 if unknown."""
    try:
        p = Path(path)
        if not p.exists():
            return 0

        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            str(p),
        ]
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if r.returncode == 0 and (r.stdout or "").strip():
            try:
                info = json.loads(r.stdout)
                for s in info.get("streams") or []:
                    if s.get("codec_type") == "video":
                        return int(s.get("height") or 0)
            except Exception:
                pass

        # Fallback: parse ffmpeg stderr for WxH
        cmd2 = ["ffmpeg", "-hide_banner", "-i", str(p)]
        r2 = subprocess.run(cmd2, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        txt = (r2.stderr or "") + "\n" + (r2.stdout or "")
        m = re.search(r"[,\s](\d{2,5})x(\d{2,5})[,\s]", txt)
        if m:
            return int(m.group(2))
    except Exception:
        return 0
    return 0


def load_info_json(job_dir: Path) -> dict:
    try:
        p = Path(job_dir) / "info.json"
        if not p.exists():
            return {}
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def validate_source(job_dir: Path, config: dict) -> tuple[bool, str]:
    """Validate source constraints (channel whitelist, min duration, min height)."""
    job_dir = Path(job_dir)

    src_cfg = ((config or {}).get("settings") or {}).get("source") or {}
    allowed = src_cfg.get("allowed_channel_ids") or []
    try:
        allowed = [str(x).strip() for x in allowed if str(x).strip()]
    except Exception:
        allowed = []

    try:
        min_duration = int(src_cfg.get("min_duration_sec") or 0)
    except Exception:
        min_duration = 0

    try:
        min_height = int((((config or {}).get("settings") or {}).get("download") or {}).get("min_height") or 0)
    except Exception:
        min_height = 0

    info = load_info_json(job_dir)
    channel_id = str(info.get("channel_id") or "").strip()
    if allowed:
        if not channel_id:
            return False, "channel_id_unknown"
        if channel_id not in allowed:
            return False, "channel_not_allowed"

    if min_duration > 0:
        try:
            dur = int(info.get("duration") or 0)
        except Exception:
            dur = 0
        if dur and dur < min_duration:
            return False, "duration_too_short"

    if min_height > 0:
        h = probe_video_height(job_dir / "input.mp4")
        if h <= 0:
            return False, "source_resolution_unknown"
        if h < min_height:
            return False, "source_too_low_res"

    return True, "ok"
