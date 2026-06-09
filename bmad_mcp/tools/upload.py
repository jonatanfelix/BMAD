"""
BMAD MCP Tools — YouTube Upload (Clean Path)
Calls YouTubeUploader.upload_video() directly.
Uses gemini_cli_provider for SEO — NOT legacy llm_provider.
Idempotency via SQLite UNIQUE(job_id, clip_no).
"""
import json
import logging
import yaml
from pathlib import Path
from typing import Dict, Any, Optional
from datetime import datetime, timedelta

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None

from bmad_mcp.config import JOBS_DIR, BMAD_ROOT
from bmad_mcp import db

logger = logging.getLogger(__name__)
SCHEDULE_ANCHOR_FILE = BMAD_ROOT / "runtime" / "schedule_anchor.json"


def _parse_hhmm(value: str) -> tuple[int, int]:
    parts = str(value or "").strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid time format: {value}")
    return int(parts[0]), int(parts[1])


def _load_anchor_state() -> Dict[str, Any]:
    try:
        if SCHEDULE_ANCHOR_FILE.exists():
            return json.loads(SCHEDULE_ANCHOR_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _save_anchor_state(data: Dict[str, Any]) -> None:
    try:
        SCHEDULE_ANCHOR_FILE.parent.mkdir(parents=True, exist_ok=True)
        SCHEDULE_ANCHOR_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _resolve_anchor_time(schedule_cfg: Dict[str, Any], now: datetime, key: str = "youtube") -> str:
    """
    Resolve daily anchor time (HH:MM).
    - fixed: use `first_slot_time`
    - daily_first_attempt: store first check time per day and reuse for the day
    """
    fallback = str(schedule_cfg.get("first_slot_time") or "08:37")
    mode = str(schedule_cfg.get("anchor_mode") or "fixed").strip().lower()
    if mode != "daily_first_attempt":
        return fallback

    day_key = now.strftime("%Y-%m-%d")
    state = _load_anchor_state()
    today = state.get(day_key, {}) if isinstance(state.get(day_key, {}), dict) else {}
    anchors = today.get("anchors", {}) if isinstance(today.get("anchors", {}), dict) else {}
    existing = anchors.get(key)
    if existing:
        return str(existing)

    try:
        set_after_hour = int(schedule_cfg.get("anchor_set_after_hour", 6) or 6)
    except Exception:
        set_after_hour = 6

    # Guard midnight drift: if the first run happens too early (e.g. 00:xx),
    # keep the configured fallback anchor instead of locking today's anchor to midnight.
    if now.hour < max(0, min(23, set_after_hour)):
        anchor = fallback
    else:
        anchor = now.strftime("%H:%M")

    anchors[key] = anchor
    today["anchors"] = anchors
    state[day_key] = today

    # Keep only latest 7 days
    keep_days = sorted(state.keys())[-7:]
    compact = {d: state[d] for d in keep_days}
    _save_anchor_state(compact)
    logger.info(f"⏱️ Schedule anchor set ({key}) for {day_key}: {anchor}")
    return anchor


def _resolve_schedule_slots(schedule_cfg: Dict[str, Any], now: datetime, key: str = "youtube") -> list[str]:
    """Resolve slots from explicit list or formula config."""
    if not isinstance(schedule_cfg, dict):
        return []

    mode = str(schedule_cfg.get("mode") or "").strip().lower()
    first_slot_time = str(schedule_cfg.get("first_slot_time") or "").strip()
    interval_min = int(schedule_cfg.get("interval_min") or 0)
    slots_count = int(schedule_cfg.get("slots_count") or 0)

    # Formula mode: first slot + fixed interval.
    if mode == "formula" or (first_slot_time and slots_count > 0):
        if not first_slot_time and str(schedule_cfg.get("anchor_mode") or "").strip().lower() != "daily_first_attempt":
            return []
        anchor_time = _resolve_anchor_time(schedule_cfg, now=now, key=key)
        hh, mm = _parse_hhmm(anchor_time)
        slots_count = max(1, slots_count)
        base = datetime(2000, 1, 1, hh, mm)
        step = max(0, interval_min)

        slots: list[str] = []
        for i in range(slots_count):
            t = base + timedelta(minutes=step * i)
            slots.append(f"{t.hour:02d}:{t.minute:02d}")
        return slots

    # Backward compatibility: explicit slots list.
    return [str(x) for x in (schedule_cfg.get("slots") or []) if str(x).strip()]


def _schedule_window_check(
    schedule_cfg: Dict[str, Any],
    uploaded_count: int,
    daily_target: Optional[int] = None,
    now_dt: Optional[datetime] = None,
    key: str = "youtube",
) -> Dict[str, Any]:
    if not isinstance(schedule_cfg, dict) or not bool(schedule_cfg.get("enabled", False)):
        return {"allowed": True}

    tz_name = str(schedule_cfg.get("timezone") or "Asia/Jakarta")
    before_min = int(schedule_cfg.get("window_before_min", 15) or 15)
    after_min = int(schedule_cfg.get("window_after_min", 15) or 15)
    first_no_backward = bool(schedule_cfg.get("first_window_backward_disabled", True))
    catchup_immediate = bool(schedule_cfg.get("catchup_immediate_if_missed", False))
    allow_first_immediate = bool(schedule_cfg.get("allow_first_immediate_if_empty", False))
    allow_until_target = bool(schedule_cfg.get("allow_immediate_until_target", False))

    try:
        target_count = int(daily_target) if daily_target is not None else None
    except Exception:
        target_count = None

    tz = None
    if ZoneInfo is not None:
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = None

    now = now_dt if now_dt is not None else (datetime.now(tz) if tz is not None else datetime.now())
    slots = _resolve_schedule_slots(schedule_cfg, now=now, key=key)
    if not slots:
        return {"allowed": True}

    if allow_until_target and target_count and int(uploaded_count or 0) < target_count:
        return {
            "allowed": True,
            "status": "SCHEDULE_UNTIL_TARGET_IMMEDIATE",
            "uploaded_count": int(uploaded_count or 0),
            "daily_target": int(target_count),
        }

    today = now.date()
    min_slot_index = max(1, int(uploaded_count or 0) + 1)

    windows = []
    for i, slot in enumerate(slots, start=1):
        hh, mm = _parse_hhmm(str(slot))
        center = datetime(today.year, today.month, today.day, hh, mm, tzinfo=(tz if tz is not None else None))
        slot_before = 0 if (i == 1 and first_no_backward) else before_min
        start = center - timedelta(minutes=slot_before)
        end = center + timedelta(minutes=after_min)
        windows.append({"slot_index": i, "center": center, "start": start, "end": end})

    # Catch-up behavior: if an earlier slot is already missed, move to next available slot.
    candidate = None
    for w in windows:
        if w["slot_index"] < min_slot_index:
            continue
        if now <= w["end"]:
            candidate = w
            break

    # Optional immediate catch-up policy:
    # If one or more required slots are already missed for today,
    # allow immediate upload instead of waiting for the next window.
    if catchup_immediate:
        missed_required = [
            w for w in windows
            if w["slot_index"] >= min_slot_index and now > w["end"]
        ]
        if missed_required:
            first_missed = missed_required[0]
            return {
                "allowed": True,
                "slot_index": first_missed["slot_index"],
                "status": "SCHEDULE_CATCHUP_IMMEDIATE",
                "window_start": first_missed["start"].isoformat(),
                "window_end": first_missed["end"].isoformat(),
            }

    if candidate is None:
        return {
            "allowed": False,
            "reason": "All upload windows are closed for today",
            "status": "SCHEDULE_WINDOW_CLOSED",
        }

    if allow_first_immediate and int(uploaded_count or 0) <= 0 and int(candidate.get("slot_index") or 0) == 1 and now < candidate["start"]:
        return {
            "allowed": True,
            "slot_index": 1,
            "status": "SCHEDULE_FIRST_IMMEDIATE",
            "window_start": candidate["start"].isoformat(),
            "window_end": candidate["end"].isoformat(),
        }

    if now < candidate["start"]:
        return {
            "allowed": False,
            "reason": "Outside upload window",
            "status": "SCHEDULE_WINDOW_CLOSED",
            "next_window_start": candidate["start"].isoformat(),
            "next_window_end": candidate["end"].isoformat(),
            "slot_index": candidate["slot_index"],
        }

    return {
        "allowed": True,
        "slot_index": candidate["slot_index"],
        "window_start": candidate["start"].isoformat(),
        "window_end": candidate["end"].isoformat(),
    }


def bmad_upload_clip_to_youtube(
    job_id: str,
    clip_no: int,
    title: str,
    description: str = "",
    tags: Optional[list] = None,
    privacy: str = "private",
) -> Dict[str, Any]:
    """
    Upload 1 clip to YouTube with idempotency check.
    Clean path: uses YouTubeUploader directly, no runner.py dependency.
    """
    # Idempotency: check if already uploaded
    existing = db.check_upload_exists(job_id, clip_no)
    if existing:
        logger.info(f"⏭️ Clip {clip_no} already uploaded: {existing['youtube_video_id']}")
        return {
            "status": "ALREADY_UPLOADED",
            "youtube_video_id": existing["youtube_video_id"],
            "job_id": job_id,
            "clip_no": clip_no,
        }

    # Enforce daily upload quota BEFORE attempting upload
    try:
        quota = db.get_daily_quota()
    except Exception as e:
        # Best-effort: if quota check fails, proceed (upload path will still be guarded elsewhere).
        logger.warning(f"Quota check failed; proceeding with upload: {e}")

    # Find the output file
    jd = JOBS_DIR / job_id
    if not jd.exists():
        return {"error": f"Job directory {job_id} not found"}

    # Prefer intro-composed outputs first (required hook+intro policy),
    # then fallback to non-intro legacy outputs.
    video_path = None
    for pattern in [
        f"output_vertical_{clip_no}_intro.mp4",
        f"output_vertical_{clip_no:02d}_intro.mp4",
        f"output_vertical_clip{clip_no}_intro.mp4",
        f"output_vertical_{clip_no}.mp4",
        f"output_vertical_{clip_no:02d}.mp4",
        f"output_vertical_clip{clip_no}.mp4",
    ]:
        candidate = jd / pattern
        if candidate.exists():
            video_path = candidate
            break

    # Fallback: glob for any output vertical and index by position
    if not video_path:
        outputs = sorted(jd.glob("output_vertical_*.mp4"))
        if clip_no <= len(outputs):
            video_path = outputs[clip_no - 1]

    if not video_path or not video_path.exists():
        return {"error": f"Output video for clip {clip_no} not found in {jd}"}

    transcript_text_hint = ""
    try:
        from modules.retention_features import join_transcript_text

        transcript_text_hint = join_transcript_text(jd / f"transcript_{int(clip_no)}.json")
    except Exception:
        transcript_text_hint = ""

    source_title_hint = ""
    try:
        state_path = jd / "state.json"
        if state_path.exists():
            state_obj = json.loads(state_path.read_text(encoding="utf-8"))
            source_title_hint = str((((state_obj.get("stages") or {}).get("DOWNLOAD") or {}).get("result") or {}).get("title") or "").strip()
    except Exception:
        source_title_hint = ""

    # Load config & init uploader
    try:
        config_path = BMAD_ROOT / "config" / "app_config.yaml"
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))

        # Sync quota target from config
        try:
            desired_target = int((config.get('youtube', {}) or {}).get('daily_quota_target') or 0)
        except Exception:
            desired_target = 0
        if desired_target > 0:
            try:
                db.set_daily_quota_target(desired_target)
            except Exception:
                pass

        # Enforce daily quota using desired target if present
        try:
            quota = db.get_daily_quota()
            uploaded = int(quota.get('uploaded_count') or 0)
            target = desired_target if desired_target > 0 else int(quota.get('target') or 0)
            if target > 0 and uploaded >= target:
                return {
                    "status": "QUOTA_REACHED",
                    "error": f"Daily upload quota reached: {uploaded}/{target}",
                    "job_id": job_id,
                    "clip_no": clip_no,
                }
        except Exception as e:
            logger.warning(f"Quota enforcement failed; proceeding with upload: {e}")

        # Enforce upload schedule windows (optional but enabled in config).
        try:
            schedule_cfg = (config.get('youtube', {}) or {}).get('upload_schedule', {}) or {}
            schedule_result = _schedule_window_check(schedule_cfg, uploaded_count=uploaded, daily_target=target)
            if not schedule_result.get("allowed"):
                return {
                    "status": schedule_result.get("status", "SCHEDULE_WINDOW_CLOSED"),
                    "error": schedule_result.get("reason", "Outside upload schedule window"),
                    "job_id": job_id,
                    "clip_no": clip_no,
                    "schedule": schedule_result,
                }
        except Exception as e:
            logger.warning(f"Schedule window check failed; proceeding with upload: {e}")

        if not (config.get('youtube', {}) or {}).get('enabled', False):
            return {
                "status": "UPLOAD_DISABLED",
                "error": "YouTube uploads disabled in config (youtube.enabled=false)",
                "job_id": job_id,
                "clip_no": clip_no,
            }

        # STRICT pre-upload text quality gate (run after quota+enabled checks)
        try:
            from modules.upload_quality_gate import evaluate_clip_for_upload

            ok, reasons, _metrics = evaluate_clip_for_upload(jd, int(clip_no), config=config, transcript_text_hint="")
            if not ok:
                return {
                    "status": "QUALITY_GATE_BLOCKED",
                    "error": "Clip failed strict text quality gate",
                    "reasons": reasons,
                    "job_id": job_id,
                    "clip_no": clip_no,
                }
        except Exception as e:
            logger.warning(f"Quality gate check failed in MCP upload tool; proceeding: {e}")

        try:
            from modules.youtube_uploader import generate_seo_metadata

            seo = generate_seo_metadata(
                provider=None,
                clip_title=source_title_hint or title or job_id,
                hook_text=transcript_text_hint,
                content_type=str((((config.get("settings") or {}).get("moment_selection") or {}).get("content_type") or "general")),
                config=config,
                seed_title=title,
            )
            if not seo.get("ok"):
                return {
                    "status": str(seo.get("status") or "HOLD_REQUIRED"),
                    "error": str(seo.get("error") or "Metadata model rejected this clip"),
                    "reasons": seo.get("reasons") or [],
                    "job_id": job_id,
                    "clip_no": clip_no,
                }
            title = str(seo.get("title") or title or "").strip()
            description = str(seo.get("description") or description or "").strip()
            tags = seo.get("tags") or tags or []
        except Exception as e:
            logger.warning(f"SEO model generation failed in MCP upload tool; proceeding to hold: {e}")
            return {
                "status": "HOLD_REQUIRED",
                "error": f"Metadata model generation failed: {e}",
                "job_id": job_id,
                "clip_no": clip_no,
            }

        # STRICT title gate: block transcript-ish/context-dependent titles.
        try:
            from modules.upload_title_gate import evaluate_title_for_upload

            ok_title, title_reasons, title_metrics = evaluate_title_for_upload(
                title,
                config=config,
                source_title=source_title_hint,
                transcript_text=transcript_text_hint,
            )
            if not ok_title:
                return {
                    "status": "HOLD_REQUIRED",
                    "error": "Weak title blocked before upload",
                    "reasons": title_reasons,
                    "metrics": title_metrics,
                    "job_id": job_id,
                    "clip_no": clip_no,
                }
        except Exception as e:
            logger.warning(f"Title gate check failed in MCP upload tool; proceeding: {e}")

        # Enforce minimum interval between SUCCESSFUL uploads (cooldown)
        try:
            min_interval = int((config.get('youtube', {}) or {}).get('min_upload_interval_sec') or 0)
        except Exception:
            min_interval = 0

        cd = db.is_upload_cooldown_active(min_interval)
        if cd.get('active'):
            return {
                "status": "COOLDOWN_ACTIVE",
                "error": f"Upload cooldown active (remaining_sec={cd.get('remaining_sec')})",
                "job_id": job_id,
                "clip_no": clip_no,
            }

        # Prevent concurrent uploads (inflight lock)
        inflight_owner = f"upload:{job_id}:{clip_no}"
        if not db.acquire_lock("upload_inflight", owner=inflight_owner, ttl_seconds=3600):
            return {
                "status": "UPLOAD_INFLIGHT",
                "error": "Another upload is in progress",
                "job_id": job_id,
                "clip_no": clip_no,
            }

        from modules.youtube_uploader import YouTubeUploader
        active_profile = config.get("youtube", {}).get("active_profile", "default")
        uploader = YouTubeUploader(config, profile=active_profile)

        if not uploader.is_authenticated():
            return {"error": "YouTube uploader not authenticated. Run OAuth flow first."}

    except Exception as e:
        return {"error": f"Failed to init uploader: {e}"}

    # Upload
    try:
        result = uploader.upload_video(
            video_path=str(video_path),
            title=title[:100],
            description=description[:5000],
            tags=tags or [],
            privacy_status=privacy,
        )

        if result.get("success"):
            video_id = result["video_id"]
            db.record_upload(job_id, clip_no, video_id, title, privacy)
            db.increment_upload_count()
            logger.info(f"✅ Uploaded clip {clip_no}: {result['url']}")
            return {
                "status": "UPLOADED",
                "youtube_video_id": video_id,
                "url": result["url"],
                "job_id": job_id,
                "clip_no": clip_no,
            }
        else:
            return {"status": "FAILED", "error": result.get("error", "Unknown upload error")}

    except Exception as e:
        return {"status": "FAILED", "error": str(e)}

    finally:
        try:
            db.release_lock("upload_inflight")
        except Exception:
            pass
