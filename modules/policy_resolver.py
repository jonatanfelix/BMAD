from __future__ import annotations

from typing import Any, Dict


def _as_dict(v: Any) -> Dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _safe_float(v: Any, default: float) -> float:
    try:
        return float(v)
    except Exception:
        return float(default)


def _safe_int(v: Any, default: int) -> int:
    try:
        return int(v)
    except Exception:
        return int(default)


def _settings_root(config: Dict[str, Any] | None) -> Dict[str, Any]:
    c = _as_dict(config)
    s = _as_dict(c.get("settings"))
    return s if s else c


def resolve_duration_contract(config: Dict[str, Any] | None) -> Dict[str, Any]:
    """Single source of truth for core/intro/total duration constraints.

    Returns values in seconds:
      - min_core_sec / max_core_sec: clip body before intro
      - min_total_sec / max_total_sec: rendered clip + intro
      - intro_min_sec / intro_max_sec
      - intro_padding_sec
      - strict_total_duration: whether total cap constrains core cap
    """
    settings = _settings_root(config)

    smart_v2 = _as_dict(settings.get("smart_v2"))
    cb = _as_dict(smart_v2.get("candidate_builder"))
    framing = _as_dict(settings.get("framing"))
    upload_gate = _as_dict(settings.get("upload_gate"))
    clip_intro = _as_dict(settings.get("clip_intro"))

    intro_enabled = bool(clip_intro.get("enabled", True)) and bool(clip_intro.get("required", True))
    intro_min = max(0.0, _safe_float(clip_intro.get("min_duration_sec"), 1.5 if intro_enabled else 0.0))
    intro_max = max(intro_min, _safe_float(clip_intro.get("max_duration_sec"), 3.8 if intro_enabled else 0.0))
    intro_padding = max(0.0, _safe_float(clip_intro.get("freeze_padding_sec"), 0.15 if intro_enabled else 0.0))

    # Core candidates defaults first.
    core_min_default = _safe_float(cb.get("min_duration"), _safe_float(framing.get("min_clip_duration"), 30.0))
    core_max_default = _safe_float(cb.get("max_duration"), _safe_float(framing.get("max_clip_duration"), 180.0))

    # Total constraints for final rendered output (core + intro + padding).
    min_total = _safe_float(upload_gate.get("min_duration_sec"), core_min_default)
    max_total = _safe_float(upload_gate.get("max_duration_sec"), core_max_default)
    if max_total < min_total:
        max_total = min_total

    strict_total = bool(upload_gate.get("strict_total_duration", True))

    if intro_enabled:
        reserve_max = intro_max + intro_padding
        reserve_min = intro_min + intro_padding
    else:
        reserve_max = 0.0
        reserve_min = 0.0

    max_core_from_total = max(1.0, max_total - reserve_max)
    min_core_from_total = max(0.0, min_total - reserve_min)

    if strict_total:
        max_core = min(core_max_default, max_core_from_total)
        min_core = max(core_min_default, min_core_from_total)
    else:
        max_core = core_max_default
        min_core = core_min_default

    if max_core < min_core:
        max_core = min_core

    return {
        "min_core_sec": float(min_core),
        "max_core_sec": float(max_core),
        "min_total_sec": float(min_total),
        "max_total_sec": float(max_total),
        "intro_min_sec": float(intro_min),
        "intro_max_sec": float(intro_max),
        "intro_padding_sec": float(intro_padding),
        "intro_enabled": bool(intro_enabled),
        "strict_total_duration": bool(strict_total),
        "derived_from": {
            "candidate_builder_min": float(core_min_default),
            "candidate_builder_max": float(core_max_default),
            "upload_gate_min": float(min_total),
            "upload_gate_max": float(max_total),
        },
    }


def resolve_retry_policy(
    config: Dict[str, Any] | None,
    stage: str,
    *,
    default_retries: int,
    default_backoff_sec: float,
    default_max_backoff_sec: float,
    default_backoff_factor: float,
    default_jitter_sec: float = 0.0,
    default_fail_action: str = "fail",
) -> Dict[str, Any]:
    """Resolve normalized retry policy for a stage.

    Reads config path:
      settings.retry_policy.stages.<stage>
    with keys: retries, backoff_sec, max_backoff_sec, backoff_factor, jitter_sec, fail_action
    """
    settings = _settings_root(config)
    retry_root = _as_dict(settings.get("retry_policy"))
    stages = _as_dict(retry_root.get("stages"))
    stage_cfg = _as_dict(stages.get(stage))

    retries = max(1, _safe_int(stage_cfg.get("retries"), default_retries))
    backoff_sec = max(0.1, _safe_float(stage_cfg.get("backoff_sec"), default_backoff_sec))
    max_backoff_sec = max(backoff_sec, _safe_float(stage_cfg.get("max_backoff_sec"), default_max_backoff_sec))
    backoff_factor = max(1.0, _safe_float(stage_cfg.get("backoff_factor"), default_backoff_factor))
    jitter_sec = max(0.0, _safe_float(stage_cfg.get("jitter_sec"), default_jitter_sec))
    fail_action = str(stage_cfg.get("fail_action") or default_fail_action).strip().lower() or default_fail_action

    return {
        "retries": int(retries),
        "backoff_sec": float(backoff_sec),
        "max_backoff_sec": float(max_backoff_sec),
        "backoff_factor": float(backoff_factor),
        "jitter_sec": float(jitter_sec),
        "fail_action": str(fail_action),
    }
