import json
from pathlib import Path
import re

from modules.retention_features import load_transcript_words, join_transcript_text, compute_retention_score
from modules.policy_resolver import resolve_duration_contract


def _load_clarity(job_dir: Path) -> dict:
    try:
        p = Path(job_dir) / "clarity_report.json"
        if not p.exists():
            return {}
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _clarity_clip(job_dir: Path, clip_no: int) -> dict:
    rep = _load_clarity(job_dir)
    for c in rep.get("clips") or []:
        try:
            if int(c.get("clip_no")) == int(clip_no):
                return c
        except Exception:
            continue
    return {}


_CURIOSITY_PATTERNS = (
    r"\bkenapa\b",
    r"\bkok\b",
    r"\bgimana\b",
    r"\bapa\s+jadinya\b",
    r"\btau\s+gak\b",
    r"\btahu\s+gak\b",
    r"\bternyata\b",
    r"\brahasia\b",
    r"\bfakta\b",
    r"\byang\s+bikin\b",
    r"\byang\s+membuat\b",
)

_SPECIFICITY_PATTERNS = (
    r"\d+",  # numbers
    r"\b(rp|idr)\b",
    r"\b(juta|miliar|triliun|ribu)\b",
    r"\b(persen|%)\b",
    r"\b(tahun|bulan|hari|jam|menit|detik)\b",
    r"\b(pertama|kedua|ketiga|keempat|kelima)\b",
)

_EMOTIONAL_PATTERNS = (
    r"\bgila\b",
    r"\bparah\b",
    r"\bngeri\b",
    r"\bbahaya\b",
    r"\bserem\b",
    r"\bkaget\b",
    r"\bsedih\b",
    r"\bmarah\b",
    r"\btakut\b",
    r"\bkecewa\b",
)


def _hook_signal_flags(hook_text: str) -> dict:
    t = (hook_text or "").lower().strip()
    if not t:
        return {"curiosity": False, "specificity": False, "emotional": False}

    def _any(pats: tuple[str, ...]) -> bool:
        return any(re.search(p, t, flags=re.IGNORECASE) for p in pats)

    return {
        "curiosity": _any(_CURIOSITY_PATTERNS) or ("?" in hook_text),
        "specificity": _any(_SPECIFICITY_PATTERNS),
        "emotional": _any(_EMOTIONAL_PATTERNS),
    }


def _hook_text_from_transcript(text: str, words: list | None, window_sec: float = 3.0) -> str:
    # Prefer timing-aware window
    try:
        if words:
            w = [x.word for x in words if float(getattr(x, "end", 0.0) or 0.0) <= float(window_sec)]
            if w:
                return " ".join(w).strip()
    except Exception:
        pass

    # Fallback: first N words
    try:
        toks = (text or "").replace("\n", " ").split()
        return " ".join(toks[:14]).strip()
    except Exception:
        return ""


def evaluate_clip_for_upload(job_dir: Path, clip_no: int, config: dict | None = None, transcript_text_hint: str = "") -> tuple[bool, list[str], dict]:
    """Strict upload gate.

    Returns: (ok_to_upload, reasons, metrics)
    - Uses transcript_<clip_no>.json when available for timing-based checks.
    - Uses clarity_report.json only if it already exists (no generation here).
    """
    cfg = config or {}
    gate_cfg = (((cfg.get("settings") or {}).get("upload_gate") or {}) if isinstance(cfg, dict) else {})

    # Thresholds (strict defaults) — duration uses derived contract (core clip duration).
    contract = resolve_duration_contract(cfg)
    min_dur = float(contract.get("min_core_sec") or gate_cfg.get("min_duration_sec", 15) or 15)
    max_dur = float(contract.get("max_core_sec") or gate_cfg.get("max_duration_sec", 60) or 60)
    min_ret = int(gate_cfg.get("min_retention_score", 55) or 55)
    max_initial_silence = float(gate_cfg.get("max_initial_silence_sec", 1.0) or 1.0)
    max_dead_air_ratio = float(gate_cfg.get("max_dead_air_ratio", 0.18) or 0.18)
    min_hook = float(gate_cfg.get("min_hook", 0.35) or 0.35)

    # Positive hook signal (soft by default)
    require_positive = bool(gate_cfg.get("require_positive_hook_signal", False))

    # Clarity hybrid
    clarity_strict = bool(gate_cfg.get("use_clarity_if_present", True))
    clarity_min_self = float(gate_cfg.get("clarity_min_self_contained", 0.75) or 0.75)
    clarity_min_logic = float(gate_cfg.get("clarity_min_logic", 0.7) or 0.7)

    jd = Path(job_dir)
    tpath = jd / f"transcript_{int(clip_no)}.json"
    words = load_transcript_words(tpath)

    # Text fallback order: hint (from moment) -> transcript file
    text = (transcript_text_hint or "").strip()
    if not text:
        text = join_transcript_text(tpath)

    # Duration estimation: prefer last word end; fallback to 0
    duration = 0.0
    if words:
        duration = max(0.0, float(words[-1].end))
    elif text:
        # Very rough fallback: 2.6 words/sec
        duration = max(0.0, len(text.split()) / 2.6)

    score, ret_reasons, metrics = compute_retention_score(text, duration, words_timing=(words if words else None))
    metrics["retention_score"] = score

    hook_text = _hook_text_from_transcript(text, words if words else None, window_sec=float(gate_cfg.get("hook_window_sec", 3.0) or 3.0))
    signals = _hook_signal_flags(hook_text)
    metrics["hook_text"] = hook_text
    metrics["hook_positive_signals"] = signals

    reasons: list[str] = []
    reasons.extend(ret_reasons)

    # Hard duration gate
    if duration and duration < min_dur:
        reasons.append(f"GATE_DURATION_SHORT:{duration:.1f}s<{min_dur:.0f}s")
    if duration and duration > max_dur:
        reasons.append(f"GATE_DURATION_LONG:{duration:.1f}s>{max_dur:.0f}s")

    # Hook + pacing gate
    if float(metrics.get("initial_silence") or 0.0) > max_initial_silence:
        reasons.append(f"GATE_INITIAL_SILENCE:{metrics.get('initial_silence'):.2f}s")
    if float(metrics.get("hook") or 0.0) < min_hook:
        reasons.append(f"GATE_HOOK_LOW:{metrics.get('hook'):.2f}")

    if not (signals.get("curiosity") or signals.get("specificity") or signals.get("emotional")):
        if require_positive:
            reasons.append("GATE_WEAK_HOOK_SIGNAL")
        else:
            reasons.append("WARN_WEAK_HOOK")
    if float(metrics.get("dead_air_ratio") or 0.0) > max_dead_air_ratio:
        reasons.append(f"GATE_DEAD_AIR_HIGH:{metrics.get('dead_air_ratio'):.2f}")
    if int(score) < min_ret:
        reasons.append(f"GATE_RETENTION_LOW:{score}<{min_ret}")

    # Clarity (hybrid: only if file exists)
    if clarity_strict:
        clip = _clarity_clip(jd, int(clip_no))
        if clip:
            dec = str(clip.get("decision") or "").upper().strip()
            if dec == "DROP":
                reasons.append("CLARITY_DROP")
            try:
                self_contained = float(clip.get("self_contained") or 0.0)
            except Exception:
                self_contained = 0.0
            try:
                logic = float(clip.get("logic_coherence") or 0.0)
            except Exception:
                logic = 0.0
            needs_more_setup = bool(clip.get("needs_more_setup"))
            dangling = bool(clip.get("dangling_reference"))
            if needs_more_setup and self_contained < clarity_min_self:
                reasons.append(f"CLARITY_NEEDS_SETUP:{self_contained:.2f}")
            if dangling and self_contained < (clarity_min_self + 0.05):
                reasons.append(f"CLARITY_DANGLING:{self_contained:.2f}")
            if logic and logic < clarity_min_logic:
                reasons.append(f"CLARITY_LOGIC_LOW:{logic:.2f}")

    # Decide: strict = must have no gate reasons starting with GATE_/CLARITY_
    blockers = [r for r in reasons if r.startswith("GATE_") or r.startswith("CLARITY_")]
    ok = len(blockers) == 0

    # Keep reasons bounded
    return ok, reasons[:6], metrics


def gate_clip_list(job_dir: Path, clips: list[dict], config: dict | None = None) -> tuple[list[dict], list[dict]]:
    """Apply strict upload gate to a list of clip dicts.

    Returns (passed, blocked).

    Each passed clip is copied and gets an `upload_gate` field:
      {"ok": True, "reasons": [...], "metrics": {...}}
    Each blocked entry is a small dict with `clip_idx` + `reasons`.
    """
    if not clips:
        return [], []

    cfg = config or {}
    gate_cfg = (((cfg.get("settings") or {}).get("upload_gate") or {}) if isinstance(cfg, dict) else {})
    if gate_cfg.get("enabled") is False:
        return list(clips), []

    passed: list[dict] = []
    blocked: list[dict] = []
    for c in clips:
        try:
            clip_idx = int(c.get("clip_idx"))
        except Exception:
            blocked.append({"clip_idx": c.get("clip_idx"), "reasons": ["GATE_BAD_CLIP_IDX"]})
            continue

        hint = ""
        try:
            hint = ((c.get("moment") or {}).get("transcript") or "")
        except Exception:
            hint = ""

        ok, reasons, metrics = evaluate_clip_for_upload(Path(job_dir), clip_idx, config=cfg, transcript_text_hint=hint)
        if ok:
            cc = dict(c)
            cc["upload_gate"] = {"ok": True, "reasons": reasons, "metrics": metrics}
            passed.append(cc)
        else:
            blocked.append({"clip_idx": clip_idx, "reasons": reasons})

    return passed, blocked
