from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

from modules.utils import extract_json_object
from modules.hook_validator import _openclaw_glm_call


REASON_ENUM = {
    "NOT_STANDALONE",
    "LOW_PAYOFF",
    "HOOK_MISMATCH",
    "TOO_MUCH_FILLER",
    "RISKY_CLAIM",
    "LOW_CLARITY",
}

ACTION_ENUM = {
    "PROCEED",
    "REGEN_HOOK",
    "REPICK_CANDIDATE",
    "ADJUST_BOUNDARY",
    "SKIP",
}


def _clean(s: Any) -> str:
    t = str(s or "").strip()
    return re.sub(r"\s+", " ", t)


def _read_transcript_excerpt(transcript_path: Path, max_chars: int = 1800) -> str:
    try:
        p = Path(transcript_path)
        if not p.exists():
            return ""
        data = json.loads(p.read_text(encoding="utf-8"))
        segments = data.get("segments") if isinstance(data, dict) else data
        if isinstance(segments, list):
            texts: List[str] = []
            for seg in segments:
                if isinstance(seg, dict):
                    txt = _clean(seg.get("text"))
                    if txt:
                        texts.append(txt)
            joined = " ".join(texts)
            return joined[:max_chars].strip()
    except Exception:
        pass
    try:
        return _clean(Path(transcript_path).read_text(encoding="utf-8"))[:max_chars].strip()
    except Exception:
        return ""


def _build_prompt(
    source_title: str,
    candidate_title: str,
    transcript_excerpt: str,
    hook_hint: str,
    clip_start: float,
    clip_end: float,
    cutpoint_table: str,
) -> str:
    return f"""
ROLE: You are a strict pre-render transcript quality grader for Indonesian short clips.
TASK: Evaluate if this clip transcript is self-contained, clear for awam audience, and has clear payoff.

Output ONLY valid JSON object with keys:
{{
  "score": <0..100 integer>,
  "pass": <true|false>,
  "reasons": ["NOT_STANDALONE"|"LOW_PAYOFF"|"HOOK_MISMATCH"|"TOO_MUCH_FILLER"|"RISKY_CLAIM"|"LOW_CLARITY"],
  "suggested_action": "PROCEED"|"REGEN_HOOK"|"REPICK_CANDIDATE"|"ADJUST_BOUNDARY"|"SKIP",
  "adjust_to_cutpoint_ids": [<string>],
  "notes": "short note"
}}

Rules:
- Use reasons enum only.
- If score >= 75 then pass=true and suggested_action=PROCEED.
- If 60..74 then pass=false and suggested_action should be REGEN_HOOK or ADJUST_BOUNDARY.
- If <60 then pass=false and suggested_action should be REPICK_CANDIDATE or SKIP.
- For adjust_to_cutpoint_ids, return empty list if not sure.
- Penalize clips that are technically correct but too niche/technical for awam viewers.
- Prefer clips with clear human stakes: risk, mistake, warning, payoff, comparison, consequence.
- If a clip mostly lists jargon, tickers, entity names, or technical explanation without simple takeaway, use LOW_PAYOFF or LOW_CLARITY.
- If the candidate title sounds like a transcript fragment or a niche finance summary instead of a clear viewer-facing promise, use HOOK_MISMATCH.

Cutpoint IDs (use only these IDs for boundary adjustment suggestions):
{cutpoint_table}

Input context:
- source_title: {_clean(source_title)}
- candidate_title: {_clean(candidate_title)}
- hook_hint: {_clean(hook_hint)}
- clip_range_sec: {float(clip_start):.2f} -> {float(clip_end):.2f}

Transcript excerpt:
<<<TRANSCRIPT>>>
{_clean(transcript_excerpt)}
<<<END_TRANSCRIPT>>>
"""


def _normalize_grade(obj: Dict[str, Any]) -> Dict[str, Any]:
    score = 0
    try:
        score = int(float(obj.get("score", 0)))
    except Exception:
        score = 0
    score = max(0, min(100, score))

    reasons_raw = obj.get("reasons") if isinstance(obj.get("reasons"), list) else []
    reasons = []
    for r in reasons_raw:
        rr = _clean(r).upper()
        if rr in REASON_ENUM and rr not in reasons:
            reasons.append(rr)

    action = _clean(obj.get("suggested_action")).upper() or "SKIP"
    if action not in ACTION_ENUM:
        action = "SKIP"

    adjust_ids = obj.get("adjust_to_cutpoint_ids") if isinstance(obj.get("adjust_to_cutpoint_ids"), list) else []
    adjust_ids = [_clean(x) for x in adjust_ids if _clean(x)]

    # Deterministic policy override
    if score >= 75:
        passed = True
        action = "PROCEED"
    elif score >= 60:
        passed = False
        if action not in {"REGEN_HOOK", "ADJUST_BOUNDARY"}:
            action = "REGEN_HOOK"
    else:
        passed = False
        if action not in {"REPICK_CANDIDATE", "SKIP"}:
            action = "REPICK_CANDIDATE"

    return {
        "score": score,
        "pass": bool(passed),
        "reasons": reasons,
        "suggested_action": action,
        "adjust_to_cutpoint_ids": adjust_ids,
        "notes": _clean(obj.get("notes")),
    }


def _build_cutpoints(transcript_path: Path) -> Tuple[List[Tuple[str, float]], Dict[str, float]]:
    points: List[float] = []
    try:
        data = json.loads(Path(transcript_path).read_text(encoding="utf-8"))
        segments = data.get("segments") if isinstance(data, dict) else data
        if isinstance(segments, list):
            for seg in segments:
                if not isinstance(seg, dict):
                    continue
                for k in ("start", "end"):
                    if k in seg:
                        try:
                            points.append(float(seg.get(k) or 0.0))
                        except Exception:
                            pass
    except Exception:
        pass

    uniq = sorted(set([round(max(0.0, p), 2) for p in points]))
    if not uniq:
        uniq = [0.0]
    # Keep prompt compact
    uniq = uniq[:120]
    rows: List[Tuple[str, float]] = []
    mapping: Dict[str, float] = {}
    for i, p in enumerate(uniq):
        cid = f"cp_{i}"
        rows.append((cid, p))
        mapping[cid] = p
    return rows, mapping


def resolve_adjusted_range(
    transcript_path: Path,
    clip_start: float,
    clip_end: float,
    adjust_to_cutpoint_ids: List[str],
) -> Dict[str, Any]:
    rows, mapping = _build_cutpoints(Path(transcript_path))
    if not rows:
        return {"ok": False, "reason": "NO_CUTPOINTS"}

    ids = [str(x or "").strip().lower() for x in (adjust_to_cutpoint_ids or []) if str(x or "").strip()]
    if not ids:
        return {"ok": False, "reason": "EMPTY_ADJUST_IDS"}

    start = float(clip_start or 0.0)
    end = float(clip_end or 0.0)

    # Heuristic mapping by position: first id -> start, second id -> end.
    if len(ids) >= 1 and ids[0] in mapping:
        start = float(mapping[ids[0]])
    if len(ids) >= 2 and ids[1] in mapping:
        end = float(mapping[ids[1]])

    if end <= start:
        return {"ok": False, "reason": "INVALID_RANGE", "start": start, "end": end}

    return {"ok": True, "start": start, "end": end, "used_ids": ids[:2]}


def grade_pre_render_transcript(
    *,
    config: Dict[str, Any],
    transcript_path: Path,
    source_title: str,
    candidate_title: str,
    hook_hint: str,
    clip_start: float,
    clip_end: float,
) -> Dict[str, Any]:
    settings = (config.get("settings") or {}) if isinstance(config, dict) else {}
    gate_cfg = (settings.get("pre_render_transcript_grade") or {}) if isinstance(settings.get("pre_render_transcript_grade"), dict) else {}

    excerpt_chars = int(gate_cfg.get("max_context_chars") or 1800)
    excerpt = _read_transcript_excerpt(Path(transcript_path), max_chars=max(500, excerpt_chars))
    if not excerpt:
        return {
            "score": 0,
            "pass": False,
            "reasons": ["LOW_CLARITY"],
            "suggested_action": "REPICK_CANDIDATE",
            "adjust_to_cutpoint_ids": [],
            "notes": "transcript_missing",
        }

    grader_cfg = {
        "model": str(gate_cfg.get("model") or "zai/glm-4.7"),
        "max_tokens": int(gate_cfg.get("max_tokens") or 700),
        "temperature": float(gate_cfg.get("temperature") or 0.1),
    }
    timeout_sec = int(gate_cfg.get("timeout_sec") or 120)
    cp_rows, _cp_map = _build_cutpoints(Path(transcript_path))
    cp_lines = [f"- {cid}: {sec:.2f}" for cid, sec in cp_rows]
    cutpoint_table = "\n".join(cp_lines) if cp_lines else "- cp_0: 0.00"
    prompt = _build_prompt(
        source_title=source_title,
        candidate_title=candidate_title,
        transcript_excerpt=excerpt,
        hook_hint=hook_hint,
        clip_start=float(clip_start or 0.0),
        clip_end=float(clip_end or 0.0),
        cutpoint_table=cutpoint_table,
    )

    raw = _openclaw_glm_call(prompt, grader_cfg=grader_cfg, timeout_sec=timeout_sec)
    obj = extract_json_object(raw)
    return _normalize_grade(obj)
