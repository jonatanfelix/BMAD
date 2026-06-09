from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List


BMAD_ROOT = Path(__file__).resolve().parents[1]
JOBS_DIR = BMAD_ROOT / "runtime" / "jobs"


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _normalize_score(value: Any, default: float = 50.0) -> float:
    try:
        score = float(value)
    except Exception:
        return float(default)
    if score <= 1.0:
        score *= 100.0
    return max(0.0, min(100.0, score))


def _find_clip_entry(items: Any, clip_no: int) -> Dict[str, Any]:
    if not isinstance(items, list):
        return {}
    for item in items:
        if int(item.get("clip_idx") or 0) == int(clip_no):
            return item if isinstance(item, dict) else {}
    idx = int(clip_no) - 1
    if 0 <= idx < len(items) and isinstance(items[idx], dict):
        return items[idx]
    return {}


def compute_clip_priority(job_id: str, clip_no: int) -> Dict[str, Any]:
    jd = JOBS_DIR / str(job_id)
    state = _read_json(jd / "state.json")
    stages = (state.get("stages") or {}) if isinstance(state, dict) else {}

    moment_entry = _find_clip_entry((((stages.get("MOMENT_SELECTION") or {}).get("result") or {}).get("clips")), clip_no)
    approval_entry = _find_clip_entry((((stages.get("APPROVAL") or {}).get("result") or {}).get("clips")), clip_no)
    transcript_stage = ((stages.get(f"PRE_RENDER_QUALITY_{int(clip_no)}") or {}).get("result") or {})
    hook_stage = ((stages.get(f"HOOK_VALIDATE_{int(clip_no)}") or {}).get("result") or {})
    hook_grade = (hook_stage.get("grade") or {}) if isinstance(hook_stage, dict) else {}
    metrics = ((((approval_entry.get("upload_gate") or {}) if isinstance(approval_entry, dict) else {}).get("metrics") or {}))

    retention_score = _normalize_score(metrics.get("retention_score"), default=50.0)
    hook_overall = hook_grade.get("overall")
    hook_score = max(0.0, min(10.0, float(hook_overall))) if hook_overall is not None else None
    transcript_score = _normalize_score(transcript_stage.get("score"), default=50.0)
    heuristic_score = _normalize_score(((moment_entry.get("moment") or {}) if isinstance(moment_entry, dict) else {}).get("score"), default=50.0)

    duration = 0.0
    dead_air_ratio = 1.0
    try:
        duration = float(metrics.get("duration") or 0.0)
    except Exception:
        duration = 0.0
    try:
        dead_air_ratio = float(metrics.get("dead_air_ratio") or 1.0)
    except Exception:
        dead_air_ratio = 1.0

    viral_score = (
        retention_score * 0.35
        + ((hook_score * 10.0) if hook_score is not None else 50.0) * 0.30
        + transcript_score * 0.20
        + heuristic_score * 0.15
    )

    if str(hook_grade.get("verdict") or "").upper() == "ACCEPT":
        viral_score += 5.0
    if 30.0 <= duration <= 60.0:
        viral_score += 3.0
    if dead_air_ratio < 0.05:
        viral_score += 2.0

    return {
        "job_id": str(job_id),
        "clip_no": int(clip_no),
        "viral_priority_score": round(viral_score, 2),
        "retention_score": round(retention_score, 2),
        "hook_score": round(hook_score, 2) if hook_score is not None else None,
        "transcript_score": round(transcript_score, 2),
        "heuristic_score": round(heuristic_score, 2),
        "duration": round(duration, 2),
        "dead_air_ratio": round(dead_air_ratio, 4),
        "hook_verdict": str(hook_grade.get("verdict") or "").upper(),
        "hook_text": str(hook_stage.get("hook_text") or "").strip(),
    }


def sort_pending_uploads(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    enriched = []
    for row in rows or []:
        data = dict(row)
        priority = compute_clip_priority(data.get("job_id"), data.get("clip_no"))
        data["priority"] = priority
        enriched.append(data)

    enriched.sort(
        key=lambda row: (
            float(((row.get("priority") or {}).get("viral_priority_score") or 0.0)),
            str(row.get("created_at") or ""),
            -int(row.get("upload_id") or 0),
        ),
        reverse=True,
    )
    return enriched
