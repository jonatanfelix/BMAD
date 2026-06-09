"""
BMAD MCP Tools — Daily Quota Orchestration
Autonomous loop: discover → submit → wait → evaluate → upload → repeat
Anti-infinite guards: max_source_to_try, max_attempts_per_source, max_jobs_per_day
"""
import json
import time
import logging
from datetime import datetime
from typing import Dict, Any, Optional

import yaml

from bmad_mcp import db
from bmad_mcp.config import CONFIG_PATH
from bmad_mcp.tools.sources import yt_list_new_uploads, bmad_register_sources
from bmad_mcp.tools.jobs import bmad_submit_job, bmad_wait_for_job, bmad_get_job_status
from bmad_mcp.tools.evaluation import bmad_generate_text_pack, bmad_evaluate_clarity
from bmad_mcp.tools.upload import _schedule_window_check, bmad_upload_clip_to_youtube

logger = logging.getLogger(__name__)

_DEFERRABLE_UPLOAD_STATUSES = {
    "UPLOAD_DISABLED",
    "SCHEDULE_WINDOW_CLOSED",
    "SCHEDULE_CLOSED_TODAY",
    "COOLDOWN_ACTIVE",
    "QUOTA_REACHED",
    "UPLOAD_INFLIGHT",
}

_HOLD_UPLOAD_STATUSES = {
    "HOLD_REQUIRED",
    "TITLE_GATE_BLOCKED",
}


def _is_auth_bot_failure(text: str) -> bool:
    clean = str(text or "").lower()
    patterns = (
        "sign in to confirm you're not a bot",
        "this request was detected as a bot",
        "use --cookies-from-browser or --cookies",
        "po_token",
        "captcha",
        "confirm you're not a bot",
    )
    return any(p in clean for p in patterns)


def _pending_upload_inventory(limit: int = 1000) -> Dict[str, Any]:
    items = db.list_pending_uploads(limit=limit) or []
    return {
        "queued": len(items),
        "items": items,
    }


def _check_source_intake_schedule(uploaded_count: int, daily_target: int) -> Dict[str, Any]:
    try:
        if not CONFIG_PATH.exists():
            return {"allowed": True}
        cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
        yt_cfg = (cfg.get("youtube") or {}) if isinstance(cfg, dict) else {}
        schedule_cfg = (yt_cfg.get("upload_schedule") or {}) if isinstance(yt_cfg, dict) else {}
        if not isinstance(schedule_cfg, dict) or not bool(schedule_cfg.get("enabled", False)):
            return {"allowed": True}
        return _schedule_window_check(
            schedule_cfg,
            uploaded_count=uploaded_count,
            daily_target=daily_target,
        )
    except Exception as e:
        logger.warning(f"Schedule gate check failed in orchestration; proceeding: {e}")
        return {"allowed": True}


def _drain_pending_uploads(max_uploads: int, upload_privacy: str) -> Dict[str, Any]:
    """Try uploading queued clips first before discovering new sources."""
    try:
        max_uploads = int(max_uploads)
    except Exception:
        max_uploads = 0
    if max_uploads <= 0:
        return {"tried": 0, "uploaded": 0, "deferred": 0, "held": 0, "failed": 0, "items": []}

    pending = db.list_pending_uploads(limit=max(10, max_uploads * 5))
    try:
        from modules.upload_priority import sort_pending_uploads

        pending = sort_pending_uploads(pending)
    except Exception:
        pass
    items = []
    uploaded = 0
    deferred = 0
    held = 0
    failed = 0
    stopped_status = ""
    stopped_reason = ""

    for row in pending:
        if uploaded >= max_uploads:
            break

        job_id = str(row.get("job_id") or "")
        clip_no = int(row.get("clip_no") or 0)
        if not job_id or clip_no <= 0:
            continue

        title = str(row.get("title") or "").strip() or f"Clip {clip_no} - {job_id}"
        privacy = str(row.get("privacy") or upload_privacy or "public")

        result = bmad_upload_clip_to_youtube(
            job_id=job_id,
            clip_no=clip_no,
            title=title,
            privacy=privacy,
        )
        status = str(result.get("status") or "FAILED").upper()

        if status in ("UPLOADED", "ALREADY_UPLOADED"):
            uploaded += 1
            db.update_upload_status(job_id, clip_no, "UPLOADED")
            items.append({"job_id": job_id, "clip_no": clip_no, "decision": status})
            continue

        if status in _DEFERRABLE_UPLOAD_STATUSES:
            deferred += 1
            db.update_upload_status(job_id, clip_no, "DEFERRED")
            items.append({
                "job_id": job_id,
                "clip_no": clip_no,
                "decision": "DEFERRED",
                "reason": result.get("error") or result.get("status"),
            })
            # Schedule/cooldown/quota/disabled means stop trying further for now.
            if status in {"UPLOAD_DISABLED", "SCHEDULE_WINDOW_CLOSED", "SCHEDULE_CLOSED_TODAY", "COOLDOWN_ACTIVE", "QUOTA_REACHED"}:
                stopped_status = status
                stopped_reason = str(result.get("error") or result.get("status") or "")
                break
            continue

        if status in _HOLD_UPLOAD_STATUSES:
            held += 1
            db.update_upload_status(job_id, clip_no, "HOLD")
            items.append({
                "job_id": job_id,
                "clip_no": clip_no,
                "decision": "HOLD",
                "reason": result.get("error") or result.get("status"),
            })
            continue

        failed += 1
        db.update_upload_status(job_id, clip_no, "FAILED")
        items.append({
            "job_id": job_id,
            "clip_no": clip_no,
            "decision": "FAILED",
            "error": result.get("error") or result.get("status"),
        })

    return {
        "tried": len(items),
        "uploaded": uploaded,
        "deferred": deferred,
        "held": held,
        "failed": failed,
        "items": items,
        "stopped_status": stopped_status,
        "stopped_reason": stopped_reason,
    }


def bmad_daily_quota_run(
    target_uploads: int = 4,
    source_channel_id: str = "",
    max_source_to_try: int = 20,
    max_attempts_per_source: int = 3,
    max_jobs_per_day: int = 40,
    upload_privacy: str = "public",
    job_timeout_sec: int = 3600,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Run autonomous daily upload loop until target is reached.
    
    Guards:
    - max_source_to_try: stop after trying N source videos
    - max_attempts_per_source: retry ladder per source (max 3)
    - max_jobs_per_day: hard cap on total BMAD jobs submitted
    """
    today = datetime.now().strftime("%Y-%m-%d")
    lock_key = f"daily_run_{today}"

    # Acquire lock (prevent concurrent runs)
    if not db.acquire_lock(lock_key, ttl_seconds=7200):
        return {"error": f"Another daily run is already active for {today}"}

    try:
        quota = db.get_daily_quota(today)
        uploaded_so_far = quota.get("uploaded_count", 0)
        remaining = target_uploads - uploaded_so_far

        pending_uploads = {"tried": 0, "uploaded": 0, "deferred": 0, "failed": 0, "items": []}
        if not dry_run:
            pending_uploads = _drain_pending_uploads(max_uploads=remaining, upload_privacy=upload_privacy)
        if pending_uploads.get("uploaded"):
            quota = db.get_daily_quota(today)
            uploaded_so_far = quota.get("uploaded_count", 0)
            remaining = target_uploads - uploaded_so_far

        pending_inventory = _pending_upload_inventory()
        effective_ready = int(uploaded_so_far) + int(pending_inventory.get("queued") or 0)

        pending_stop = str(pending_uploads.get("stopped_status") or "").upper()
        if pending_stop in {"UPLOAD_DISABLED", "SCHEDULE_WINDOW_CLOSED", "SCHEDULE_CLOSED_TODAY", "COOLDOWN_ACTIVE", "QUOTA_REACHED"}:
            return {
                "date": today,
                "target": target_uploads,
                "uploaded": uploaded_so_far,
                "message": "Upload intake paused",
                "pending_uploads": pending_uploads,
                "pending_upload_inventory": pending_inventory,
            }

        if target_uploads > 0 and effective_ready >= target_uploads:
            return {
                "date": today,
                "target": target_uploads,
                "uploaded": uploaded_so_far,
                "message": "Daily target already covered by ready inventory",
                "pending_uploads": pending_uploads,
                "pending_upload_inventory": pending_inventory,
            }

        if remaining <= 0:
            return {"date": today, "target": target_uploads, "uploaded": uploaded_so_far,
                    "message": "Daily target already reached",
                    "pending_uploads": pending_uploads,
                    "pending_upload_inventory": pending_inventory}

        intake_schedule = _check_source_intake_schedule(
            uploaded_count=uploaded_so_far,
            daily_target=target_uploads,
        )
        if not intake_schedule.get("allowed"):
            pending_uploads = dict(pending_uploads)
            pending_uploads["stopped_status"] = str(intake_schedule.get("status") or "SCHEDULE_WINDOW_CLOSED")
            pending_uploads["stopped_reason"] = str(intake_schedule.get("reason") or "Outside upload window")
            return {
                "date": today,
                "target": target_uploads,
                "uploaded": uploaded_so_far,
                "message": "Upload intake paused",
                "pending_uploads": pending_uploads,
                "pending_upload_inventory": pending_inventory,
            }

        # Discover sources
        sources_result = {"items": []}
        if source_channel_id:
            sources_result = yt_list_new_uploads(source_channel_id, max_results=max_source_to_try)
            if "error" not in sources_result:
                bmad_register_sources(sources_result.get("items", []))

        # Get unprocessed sources; prefer the ranked order returned by discovery.
        available_sources = []
        ranked_ids = [str((x or {}).get("source_id") or "").strip() for x in (sources_result.get("items") or []) if str((x or {}).get("source_id") or "").strip()]
        if ranked_ids:
            for source_id in ranked_ids:
                src = db.get_source(source_id)
                if src and str(src.get("status") or "NEW").upper() in {"NEW", "QUEUED"}:
                    available_sources.append(src)
        if not available_sources:
            available_sources = db.get_unprocessed_sources(limit=max_source_to_try)
        if not available_sources:
            return {"date": today, "target": target_uploads, "uploaded": uploaded_so_far,
                    "message": "No unprocessed sources available",
                    "pending_uploads": pending_uploads}

        results = []
        jobs_submitted = 0
        total_uploaded = uploaded_so_far

        for source in available_sources:
            pending_inventory = _pending_upload_inventory()
            effective_ready = int(total_uploaded) + int(pending_inventory.get("queued") or 0)
            if target_uploads > 0 and effective_ready >= target_uploads:
                break
            if total_uploaded >= target_uploads:
                break
            if jobs_submitted >= max_jobs_per_day:
                break

            source_id = source["source_id"]
            url = source["url"]
            attempts = source.get("attempts", 0)
            last_error = str(source.get("last_error") or "")

            if attempts >= max_attempts_per_source:
                if _is_auth_bot_failure(last_error):
                    db.update_source_status(source_id, "QUEUED", f"Auth retry needed: {last_error}", increment_attempts=False)
                    results.append({"source_id": source_id, "decision": "AUTH_RETRY", "error": last_error})
                else:
                    db.update_source_status(source_id, "BLACKLISTED", "Max attempts exceeded")
                    results.append({"source_id": source_id, "decision": "BLACKLISTED"})
                continue

            logger.info(f"📹 Processing source: {source_id} (attempt {attempts + 1})")

            if dry_run:
                results.append({"source_id": source_id, "decision": "DRY_RUN_SKIP"})
                continue

            # Submit job
            submit_result = bmad_submit_job(url)
            if "error" in submit_result:
                submit_error = str(submit_result["error"])
                db.update_source_status(
                    source_id,
                    "QUEUED",
                    submit_error,
                    increment_attempts=not _is_auth_bot_failure(submit_error),
                )
                results.append({"source_id": source_id, "decision": "SUBMIT_FAILED",
                                "error": submit_error})
                continue

            job_id = submit_result["job_id"]
            jobs_submitted += 1
            db.update_source_status(source_id, "QUEUED")

            # Wait for job completion
            wait_result = bmad_wait_for_job(job_id, timeout_sec=job_timeout_sec)
            final_state = wait_result.get("final_state", "UNKNOWN")

            if final_state == "TIMEOUT":
                db.update_source_status(source_id, "QUEUED", "Job timed out")
                results.append({"source_id": source_id, "job_id": job_id, "decision": "TIMEOUT"})
                continue

            if final_state == "FAILED":
                failure_reason = str(wait_result.get("error") or "Job failed")
                db.update_source_status(
                    source_id,
                    "QUEUED",
                    failure_reason,
                    increment_attempts=not _is_auth_bot_failure(failure_reason),
                )
                results.append({"source_id": source_id, "job_id": job_id, "decision": "FAILED", "error": failure_reason})
                continue

            # Evaluate clarity
            eval_result = bmad_evaluate_clarity(job_id)
            overall_decision = eval_result.get("overall", {}).get("decision", "SKIP")

            if overall_decision == "SKIP":
                db.update_source_status(source_id, "PROCESSED", "Low quality")
                db.update_job_status(job_id, "COMPLETED", "SKIP")
                results.append({"source_id": source_id, "job_id": job_id, "decision": "SKIP"})
                continue

            if overall_decision == "RERUN" and attempts < max_attempts_per_source - 1:
                db.update_source_status(source_id, "NEW", "Borderline, will retry")
                results.append({"source_id": source_id, "job_id": job_id, "decision": "RERUN"})
                continue

            # Upload best clip (pick first KEEP clip).
            # KEEP includes Indonesia-fit gates from bmad_evaluate_clarity.
            keep_clips = [c for c in eval_result.get("clips", []) if c.get("decision") == "KEEP"]

            if keep_clips:
                best_clip = keep_clips[0]
                clip_no = best_clip["clip_no"]
                clip_title = best_clip.get("suggested_title", f"Highlight dari {source_id}")

                upload_result = bmad_upload_clip_to_youtube(
                    job_id=job_id,
                    clip_no=clip_no,
                    title=clip_title,
                    privacy=upload_privacy,
                )

                if upload_result.get("status") in ("UPLOADED", "ALREADY_UPLOADED"):
                    total_uploaded += 1
                    db.update_source_status(source_id, "PROCESSED")
                    db.update_job_status(job_id, "COMPLETED", "UPLOAD")
                    results.append({
                        "source_id": source_id, "job_id": job_id,
                        "decision": "UPLOAD",
                        "youtube_video_id": upload_result.get("youtube_video_id"),
                    })
                elif str(upload_result.get("status") or "").upper() in _DEFERRABLE_UPLOAD_STATUSES:
                    db.enqueue_upload(job_id, clip_no, title=clip_title, privacy=upload_privacy)
                    db.update_source_status(source_id, "PROCESSED", "Upload deferred by schedule/config")
                    db.update_job_status(job_id, "COMPLETED", "DEFERRED_UPLOAD")
                    results.append({
                        "source_id": source_id,
                        "job_id": job_id,
                        "decision": "DEFERRED_UPLOAD",
                        "reason": upload_result.get("error") or upload_result.get("status"),
                    })
                elif str(upload_result.get("status") or "").upper() in _HOLD_UPLOAD_STATUSES:
                    db.enqueue_upload(job_id, clip_no, title=clip_title, privacy=upload_privacy)
                    db.update_upload_status(job_id, clip_no, "HOLD")
                    db.update_source_status(source_id, "PROCESSED", "Hold for metadata review")
                    db.update_job_status(job_id, "COMPLETED", "HOLD")
                    results.append({
                        "source_id": source_id,
                        "job_id": job_id,
                        "decision": "HOLD",
                        "reason": upload_result.get("error") or upload_result.get("status"),
                    })
                else:
                    results.append({
                        "source_id": source_id, "job_id": job_id,
                        "decision": "UPLOAD_FAILED",
                        "error": upload_result.get("error"),
                    })
            else:
                # Mandatory gate: do not upload BORDERLINE clips.
                db.update_source_status(source_id, "PROCESSED", "No KEEP clips (indo/logic gate)")
                db.update_job_status(job_id, "COMPLETED", "SKIP")
                results.append({"source_id": source_id, "job_id": job_id, "decision": "SKIP"})

        return {
            "date": today,
            "target": target_uploads,
            "uploaded": total_uploaded,
            "tried_sources": len(results),
            "jobs_submitted": jobs_submitted,
            "pending_uploads": pending_uploads,
            "pending_upload_inventory": _pending_upload_inventory(),
            "results": results,
        }

    finally:
        db.release_lock(lock_key)
