from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from modules.policy_resolver import resolve_duration_contract


def _load_json(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        return float(v)
    except Exception:
        return float(default)


def _score_from_hook_stage(stages: Dict[str, Any], clip_idx: int) -> float | None:
    hook = ((stages.get(f"HOOK_VALIDATE_{clip_idx}") or {}).get("result") or {})
    grade = hook.get("grade") if isinstance(hook.get("grade"), dict) else {}
    val = grade.get("overall_score")
    if val is None:
        return None
    try:
        return max(0.0, min(100.0, float(val) * 10.0))
    except Exception:
        return None


def _score_from_pre_render(stages: Dict[str, Any], clip_idx: int) -> float | None:
    for status in ("DONE", "FAILED"):
        st = stages.get(f"PRE_RENDER_QUALITY_{clip_idx}") or {}
        if str(st.get("status") or "").upper() != status:
            continue
        obj = st.get("result") if isinstance(st.get("result"), dict) else {}
        if "score" in obj:
            return max(0.0, min(100.0, _safe_float(obj.get("score"), 0.0)))
    return None


def _current_stage(stages: Dict[str, Any], clip_idx: int) -> str:
    order = [
        f"AUDIO_EXTRACT_{clip_idx}",
        f"TRANSCRIBE_{clip_idx}",
        f"PRE_RENDER_QUALITY_{clip_idx}",
        f"SUBTITLE_{clip_idx}",
        f"AUDIO_PROBE_{clip_idx}",
        f"DECISION_{clip_idx}",
        f"RENDER_{clip_idx}",
        f"HOOK_VALIDATE_{clip_idx}",
        f"INTRO_{clip_idx}",
    ]
    last = "UNKNOWN"
    for key in order:
        if key in stages:
            st = str((stages.get(key) or {}).get("status") or "").strip().upper()
            last = f"{key}:{st}"
    return last


def generate_job_readiness(job_dir: Path, config: Dict[str, Any], write_artifact: bool = True) -> Dict[str, Any]:
    jd = Path(job_dir)
    state = _load_json(jd / "state.json")
    stages = (state.get("stages") or {}) if isinstance(state, dict) else {}
    clips = (((stages.get("MOMENT_SELECTION") or {}).get("result") or {}).get("clips") or [])
    contract = resolve_duration_contract(config)

    upload_stage = stages.get("UPLOAD") or {}
    upload_status = str(upload_stage.get("status") or "").upper()
    upload_result = upload_stage.get("result") if isinstance(upload_stage.get("result"), dict) else {}
    defer_reason = str(upload_result.get("reason") or "").strip()

    next_retry_at = None
    try:
        if "window" in defer_reason.lower() or "outside upload window" in defer_reason.lower():
            from bmad_mcp import db
            from bmad_mcp.tools.upload import _schedule_window_check

            sched_cfg = ((config.get("youtube") or {}).get("upload_schedule") or {})
            quota = db.get_daily_quota()
            uploaded = int(quota.get("uploaded_count") or 0)
            r = _schedule_window_check(sched_cfg, uploaded_count=uploaded, daily_target=target)
            next_retry_at = r.get("next_window_start")
    except Exception:
        next_retry_at = None

    rows: List[Dict[str, Any]] = []
    for c in clips:
        try:
            clip_idx = int(c.get("clip_idx"))
        except Exception:
            continue

        moment = (c.get("moment") or {}) if isinstance(c, dict) else {}
        core_duration = max(0.0, _safe_float(moment.get("end"), 0.0) - _safe_float(moment.get("start"), 0.0))

        intro = ((stages.get(f"INTRO_{clip_idx}") or {}).get("result") or {})
        intro_duration = _safe_float(intro.get("intro_duration_sec"), 0.0)
        total_duration = core_duration + intro_duration

        hook_score = _score_from_hook_stage(stages, clip_idx)
        transcript_score = _score_from_pre_render(stages, clip_idx)
        heuristic_score = max(0.0, min(100.0, _safe_float(moment.get("score"), 0.0) * 100.0))

        score_parts = [x for x in [hook_score, transcript_score, heuristic_score] if x is not None]
        final_readiness_score = round(sum(score_parts) / len(score_parts), 2) if score_parts else None

        intro_stage = stages.get(f"INTRO_{clip_idx}") or {}
        intro_ok = str(intro_stage.get("status") or "").upper() == "DONE"

        if intro_ok and upload_status in {"DONE", "QUEUED", "SKIPPED"}:
            readiness = "READY" if upload_status == "DONE" else ("DEFERRED" if upload_status == "QUEUED" else "BLOCKED")
        elif intro_ok:
            readiness = "READY"
        else:
            readiness = "BLOCKED"

        final_path = str((intro.get("output_path") or "")).strip() or str((jd / f"output_vertical_{clip_idx}_intro.mp4"))

        rows.append(
            {
                "clip_id": clip_idx,
                "current_stage": _current_stage(stages, clip_idx),
                "readiness": readiness,
                "defer_reason": defer_reason if readiness == "DEFERRED" else "",
                "next_retry_at": next_retry_at if readiness == "DEFERRED" else "",
                "final_path": final_path,
                "hook_score": hook_score,
                "transcript_score": transcript_score,
                "heuristic_score": round(heuristic_score, 2),
                "final_readiness_score": final_readiness_score,
                "duration_core_sec": round(core_duration, 2),
                "duration_intro_sec": round(intro_duration, 2),
                "duration_total_sec": round(total_duration, 2),
                "duration_contract_min_core_sec": contract.get("min_core_sec"),
                "duration_contract_max_core_sec": contract.get("max_core_sec"),
                "duration_contract_max_total_sec": contract.get("max_total_sec"),
            }
        )

    summary = {
        "job_id": jd.name,
        "generated_at": datetime.now().isoformat(),
        "job_status": state.get("status"),
        "upload_stage": upload_status,
        "clips": rows,
    }

    if write_artifact:
        (jd / "readiness_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        with open(jd / "readiness_summary.csv", "w", encoding="utf-8", newline="") as f:
            if rows:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)
            else:
                f.write("clip_id,current_stage,readiness,defer_reason,next_retry_at,final_path\n")

    return summary
