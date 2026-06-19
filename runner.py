import logging
import sys
print(f"LOADING RUNNER FROM {__file__}")
from pathlib import Path
import time
import random
import os
import yaml

# Fix Bug #105: Unified Version String
__version__ = "3.1.0"

# Force UTF-8 for Emojis on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

print("\n\n" + "="*50)
print("!!! LOADED NEW RUNNER.PY V3.2 (IPC MODE) !!!")
print("="*50 + "\n\n")

# Add project root to path
sys.path.append(str(Path(__file__).parent))

from modules.downloader_v2 import download_video
from modules.framing_analyzer import FramingAnalyzer # Legacy/Fallback input
from modules.audio_probe import AudioProbe # v1.1
from modules.decision import DecisionEngine # v1.1
from modules.audio_extractor import extract_audio
from modules.legacy.transcriber import transcribe_audio
from modules.subtitle_generator import SubtitleGenerator
from modules.renderer import render
from modules.telegram_bot import TelegramApprovalBot
from pathlib import Path
import yaml
import time
import os
import shutil
import hashlib
import json

def extract_resolution(filename):
    """Fallback resolution extraction if ffprobe fails"""
    try:
        import re
        match = re.search(r'(\d{3,4})x(\d{3,4})', filename)
        if match:
            return int(match.group(1)), int(match.group(2))
    except Exception:
        pass
    return None, None

def _run_v2_pipeline_process(cfg, f_aud, j_dir, nch, prov, q):
    """Top-level function for multiprocessing SmartPipelineV2 to avoid CTranslate2 crashes and pickle bugs"""
    try:
        from modules.smart_pipeline_v2 import SmartPipelineV2
        pipeline = SmartPipelineV2(cfg, f_aud, j_dir, niche=nch)
        res = pipeline.run(progress_callback=None, llm_provider=prov)
        q.put(res)
    except Exception as e:
        q.put({"success": False, "error": str(e)})
from modules.legacy.moment_selector import LocalPreFilter
from modules.legacy.llm_provider import GroqProvider, GeminiProvider, LocalProvider, get_provider, ViralClipDetector, ClipCandidate
from modules.selection_feedback.use_cases.persist_upload_feature_history import (
    PersistUploadFeatureHistoryInput,
    PersistUploadFeatureHistoryUseCase,
)
from modules.utils import setup_logger, StateManager, safe_delete
from modules.queue_manager import QueueManager
from modules.config import ConfigValidator, ConfigMerger
import argparse
import shutil
import json
import os
from dotenv import load_dotenv, find_dotenv

# Load env explicitly from BMAD directory
env_path = Path(__file__).parent / ".env"
load_success = load_dotenv(env_path, override=True)

logger = logging.getLogger(__name__)


class ProcessResult:
    """Container for subprocess execution results"""
    def __init__(self, returncode: int, stdout: str, stderr: str):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
    
    def __repr__(self):
        return f"ProcessResult(rc={self.returncode})"

def substitute_env_vars(config):
    """Recursively replace ${VAR} with environment variables."""
    if isinstance(config, dict):
        return {k: substitute_env_vars(v) for k, v in config.items()}
    elif isinstance(config, list):
        return [substitute_env_vars(v) for v in config]
    elif isinstance(config, str):
        # Handle simple ${VAR} case
        if config.startswith("${") and config.endswith("}"):
            env_var = config[2:-1]
            return os.environ.get(env_var, config) # Return original (literal) if not found, or maybe empty string? 
            # Better: if not found, keep it as is, or raise warning? 
            # Let's keep it as is to avoid breaking literal strings that look like vars.
        return config
    else:
        return config

def load_config():
    config_path = Path(__file__).parent / "config" / "app_config.yaml"
    if not config_path.exists():
        raise FileNotFoundError("Config file missing: config/app_config.yaml")
    
    raw_config = yaml.safe_load(config_path.read_text())
    config = substitute_env_vars(raw_config)

    # ROBUSTNESS FIX: Check Telegram Token
    tg = config.get("telegram", {})
    token = str(tg.get("bot_token", ""))
    if tg.get("enabled") and (not token or token.startswith("${") or ":" not in token):
        print(f"⚠️ WARNING: Telegram Token Invalid ('{token}'). Disabling Telegram Approval to prevent crash.")
        config["telegram"]["enabled"] = False

    # Fix: Inject ffmpeg/ffprobe from config path into PATH
    # All subprocess calls (subprocess.run, Popen) inherit os.environ
    ffmpeg_path = config.get("hardware", {}).get("ffmpeg_path", "")
    if ffmpeg_path:
        tools_dir = str(Path(ffmpeg_path).parent)
        if os.path.isdir(tools_dir):
            current_path = os.environ.get("PATH", "")
            if tools_dir not in current_path:
                os.environ["PATH"] = tools_dir + os.pathsep + current_path
                print(f"🔧 Injected ffmpeg tools into PATH: {tools_dir}")

    return config


def _refresh_live_runtime_controls(config: dict) -> dict:
    try:
        live = load_config()
    except Exception:
        return config

    merged = dict(config or {})
    if isinstance(live, dict) and isinstance(live.get("youtube"), dict):
        merged["youtube"] = live.get("youtube") or {}
    return merged


def _get_upload_blocker_state(db_module) -> dict | None:
    blockers = (
        ("yt_quota_exceeded", "QUOTA_REACHED", "YouTube quota exceeded lock is active"),
        ("yt_upload_limit_exceeded", "UPLOAD_LIMIT_EXCEEDED", "YouTube upload limit lock is active"),
        ("yt_auth_error", "AUTH_ERROR", "YouTube auth error lock is active"),
    )
    for key, status, default_reason in blockers:
        try:
            lock = db_module.get_lock(key)
        except Exception:
            lock = None
        if lock:
            owner = str(lock.get("owner") or "").strip()
            reason = default_reason if not owner else f"{default_reason}: {owner}"
            return {"status": status, "reason": reason, "lock": lock}
    return None


def _get_queue_pause_reason(config: dict, db_module, schedule_checker=None) -> str | None:
    blocker = _get_upload_blocker_state(db_module)
    if blocker:
        return str(blocker.get("reason") or blocker.get("status") or "Upload blocked")

    yt_cfg = (config.get("youtube") or {}) if isinstance(config, dict) else {}
    if not bool(yt_cfg.get("enabled", False)):
        return "YouTube uploads disabled"

    try:
        quota = db_module.get_daily_quota()
    except Exception:
        quota = {}

    try:
        uploaded = int((quota or {}).get("uploaded_count") or 0)
    except Exception:
        uploaded = 0

    try:
        target = int(yt_cfg.get("daily_quota_target") or 0)
    except Exception:
        target = 0
    if target <= 0:
        try:
            target = int((quota or {}).get("target") or 0)
        except Exception:
            target = 0

    schedule_cfg = (yt_cfg.get("upload_schedule") or {}) if isinstance(yt_cfg, dict) else {}
    if schedule_checker is None:
        from bmad_mcp.tools.upload import _schedule_window_check as schedule_checker

    try:
        sched = schedule_checker(schedule_cfg, uploaded_count=uploaded, daily_target=target)
    except Exception:
        sched = {"allowed": True}

    if not sched.get("allowed"):
        return str(sched.get("reason") or sched.get("status") or "Outside upload window")
    return None

def get_provider(cfg):
    """Factory function to get correct provider."""
    p_name = cfg.get("moment_selection", {}).get("provider", "local")
    if p_name == "groq": return GroqProvider()
    elif p_name == "gemini": return GeminiProvider()
    elif p_name == "gemini_cli":
        from modules.gemini_cli_provider import GeminiCliProvider
        return GeminiCliProvider(cfg)
    else: return LocalProvider()

def deep_merge(base_dict, override_dict):
    """Recursive merge of dictionaries."""
    import copy
    result = copy.deepcopy(base_dict)
    for key, value in override_dict.items():
        if isinstance(value, dict) and key in result:
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _get_source_title_from_state(state: dict) -> str:
    """Best-effort source video title for clip SEO."""
    try:
        t = (
            (state.get("stages") or {})
            .get("DOWNLOAD", {})
            .get("result", {})
            .get("title")
        )
        if isinstance(t, str) and t.strip():
            return t.strip()
    except Exception:
        pass
    return ""


def _sanitize_short_title(title: str, source_title: str) -> str:
    """Avoid generic job/clip titles.

    This is intentionally conservative: it only removes clearly wrong titles.
    """
    try:
        t = (title or "").strip()
        if not t:
            return ""
        lower = t.lower()
        if "job_" in lower or " from job" in lower or lower.startswith("🔥 clip") or lower.startswith("clip "):
            return ""
        return t
    except Exception:
        return ""


def _make_transcript_title(transcript_text: str) -> str:
    """Derive a short, human title from transcript text."""
    try:
        t = (transcript_text or "").replace("\n", " ").strip()
        if not t:
            return ""
        # Prefer the first clause/sentence
        for sep in (".", "!", "?", "\u2026"):
            if sep in t[:120]:
                t = t.split(sep, 1)[0]
                break
        t = " ".join(t.split())
        if len(t) > 60:
            t = t[:60].rstrip()
        # Avoid awkward trailing connectors
        bad_end = ("dan", "tapi", "karena", "jadi", "yang")
        parts = t.split()
        if parts and parts[-1].lower() in bad_end:
            t = " ".join(parts[:-1]).strip()
        return t
    except Exception:
        return ""


def _choose_upload_title(seo_title: str, transcript_text: str, source_title: str) -> str:
    """Choose final title. Prefer transcript-based SEO; never expose clip/job ids."""
    from modules.upload_title_gate import evaluate_title_for_upload

    candidates = [
        _sanitize_short_title(seo_title, source_title),
        _make_transcript_title(transcript_text),
        (source_title or "").strip(),
    ]

    fallback = ""
    for cand in candidates:
        cand = (cand or "").strip()
        if not cand:
            continue
        if not fallback:
            fallback = cand
        ok, _reasons, _metrics = evaluate_title_for_upload(
            cand,
            source_title=source_title,
            transcript_text=transcript_text,
        )
        if ok:
            return cand
    return fallback


def _mark_no_moments_and_abort(state_mgr, logger, reason: str, set_status=None):
    msg = str(reason or "No transcript-worthy moments found").strip()
    try:
        logger.warning(f"⚠️ {msg}. Skipping full-video fallback.")
    except Exception:
        pass
    try:
        state_mgr.update_stage("MOMENT_SELECTION", "HOLD", {"reason": msg, "mode": "transcript_only"})
    except Exception:
        pass
    try:
        if callable(set_status):
            set_status("REJECTED")
    except Exception:
        pass
    return False


def _is_hook_intro_required(config: dict) -> bool:
    settings = (config or {}).get("settings", {}) if isinstance(config, dict) else {}
    hook_policy = settings.get("hook_policy", {}) if isinstance(settings, dict) else {}
    clip_intro = settings.get("clip_intro", {}) if isinstance(settings, dict) else {}
    return bool(hook_policy.get("required", True)) and bool(clip_intro.get("required", True))


def _filter_clips_by_hook_intro_stage(state: dict, clips: list[dict], config: dict):
    required = _is_hook_intro_required(config)
    if not required:
        return clips, []

    allowed = []
    blocked = []
    stages = (state or {}).get("stages", {}) if isinstance(state, dict) else {}
    for clip in clips or []:
        try:
            clip_idx = int(clip.get("clip_idx"))
        except Exception:
            blocked.append({"clip_idx": clip.get("clip_idx"), "reason": "INVALID_CLIP_IDX"})
            continue

        hook_stage = stages.get(f"HOOK_VALIDATE_{clip_idx}", {})
        intro_stage = stages.get(f"INTRO_{clip_idx}", {})

        if str(hook_stage.get("status") or "").upper() != "DONE":
            blocked.append({"clip_idx": clip_idx, "reason": "HOOK_REQUIRED_NOT_DONE"})
            continue

        if str(intro_stage.get("status") or "").upper() != "DONE":
            blocked.append({"clip_idx": clip_idx, "reason": "INTRO_REQUIRED_NOT_DONE"})
            continue

        intro_path = ((intro_stage.get("result") or {}).get("output_path") or "").strip()
        if not intro_path or not Path(intro_path).exists():
            blocked.append({"clip_idx": clip_idx, "reason": "INTRO_OUTPUT_MISSING"})
            continue

        clip2 = dict(clip)
        clip2["path"] = intro_path
        allowed.append(clip2)

    return allowed, blocked


def _strict_mode_hard_cap(config: dict) -> int | None:
    """Return strict-mode hard cap for clips/job, or None if not active."""
    try:
        settings = (config or {}).get("settings", {}) if isinstance(config, dict) else {}
        moment_cfg = settings.get("moment_selection", {}) if isinstance(settings, dict) else {}
        out_cfg = moment_cfg.get("output", {}) if isinstance(moment_cfg, dict) else {}
        if not isinstance(out_cfg, dict):
            return None

        cpv_raw = out_cfg.get("clips_per_video")
        max_cpv_raw = out_cfg.get("max_clips_per_video")

        cpv = int(cpv_raw) if cpv_raw is not None else None
        max_cpv = int(max_cpv_raw) if max_cpv_raw is not None else None

        # Strict mode signal: either key explicitly pinned to 1.
        if cpv == 1 or max_cpv == 1:
            return 1
        return None
    except Exception:
        return None


def _apply_clip_cap(items: list[dict] | list, cap: int | None):
    """Return (capped_items, dropped_count) preserving original order."""
    if not isinstance(items, list) or not cap or cap < 1:
        return items, 0
    if len(items) <= cap:
        return items, 0
    dropped = len(items) - cap
    return items[:cap], dropped


def _build_feature_history_payload(state: dict, clip: dict) -> dict:
    from modules.readiness_summary import _score_from_hook_stage, _score_from_pre_render

    stages = (state or {}).get("stages", {}) if isinstance(state, dict) else {}
    moment = clip.get("moment") if isinstance(clip, dict) else {}
    clip_idx = int(clip.get("clip_idx") or 0)
    hook_stage = stages.get(f"HOOK_VALIDATE_{clip_idx}") or {}
    hook_result = (hook_stage.get("result") or {}) if isinstance(hook_stage.get("result"), dict) else {}
    intro_stage = stages.get(f"INTRO_{clip_idx}") or {}
    intro_result = (intro_stage.get("result") or {}) if isinstance(intro_stage.get("result"), dict) else {}
    download_stage = stages.get("DOWNLOAD") or {}
    download_result = (download_stage.get("result") or {}) if isinstance(download_stage.get("result"), dict) else {}

    heuristic_score = moment.get("score") if isinstance(moment, dict) else None
    core_duration = None
    try:
        core_duration = round(max(0.0, float(moment.get("end") or 0.0) - float(moment.get("start") or 0.0)), 3)
    except Exception:
        core_duration = None
    try:
        intro_duration = float(intro_result.get("intro_duration_sec") or 0.0)
    except Exception:
        intro_duration = 0.0
    total_duration = None if core_duration is None else round(core_duration + intro_duration, 3)
    payload = {
        "heuristic_score": None if heuristic_score is None else float(heuristic_score),
        "final_score": None if heuristic_score is None else float(heuristic_score),
        "transcript_score": _score_from_pre_render(stages, clip_idx),
        "hook_score": _score_from_hook_stage(stages, clip_idx),
        "broad_audience_score": moment.get("broad_audience_score") if isinstance(moment, dict) else None,
        "low_context_risk": moment.get("low_context_risk") if isinstance(moment, dict) else None,
        "inside_joke_risk": moment.get("inside_joke_risk") if isinstance(moment, dict) else None,
        "humor_score": moment.get("humor_score") if isinstance(moment, dict) else None,
    }
    payload["feature_payload"] = {
        "source_title": download_result.get("title"),
        "candidate_title": moment.get("candidate_title") if isinstance(moment, dict) else None,
        "transcript": moment.get("transcript") if isinstance(moment, dict) else None,
        "niche": moment.get("niche") if isinstance(moment, dict) else None,
        "reason": moment.get("reason") if isinstance(moment, dict) else None,
        "llm_hook_score": moment.get("llm_hook_score") if isinstance(moment, dict) else None,
        "llm_verdict": moment.get("llm_verdict") if isinstance(moment, dict) else None,
        "llm_signals": moment.get("llm_signals") if isinstance(moment, dict) else None,
        "hook_verdict": hook_result.get("verdict"),
        "hook_signals": hook_result.get("signals"),
        "hook_stage_status": str(hook_stage.get("status") or "").upper(),
        "intro_stage_status": str(intro_stage.get("status") or "").upper(),
        "core_duration_sec": core_duration,
        "intro_duration_sec": round(intro_duration, 3),
        "total_duration_sec": total_duration,
        "intro_output_path": intro_result.get("output_path"),
    }
    return payload


def _persist_feature_history_for_clip(db_module, upload_row: dict, job_id: str, clip: dict, state: dict) -> bool:
    try:
        upload_id = int((upload_row or {}).get("upload_id") or 0)
    except Exception:
        upload_id = 0
    if upload_id <= 0:
        return False

    try:
        clip_idx = int(clip.get("clip_idx") or 0)
    except Exception:
        return False

    moment = clip.get("moment") if isinstance(clip, dict) else {}
    payload = _build_feature_history_payload(state, clip)
    use_case = PersistUploadFeatureHistoryUseCase(feedback_repo=db_module)
    use_case.execute(
        PersistUploadFeatureHistoryInput(
            upload_id=upload_id,
            job_id=str(job_id),
            clip_no=clip_idx,
            source_id="",
            source_video_id="",
            niche=str((moment or {}).get("niche") or ""),
            feature_payload=payload,
        )
    )
    return True


def _enqueue_pending_uploads(job_id: str, clips: list[dict], config: dict, reason: str, source_title: str = "", state: dict | None = None):
    """Queue ready clips for later scheduled upload."""
    queued = []
    try:
        from bmad_mcp import db as mcp_db
    except Exception:
        return queued

    privacy = str((config.get("youtube", {}) or {}).get("privacy_status", "public"))
    for clip in clips or []:
        try:
            clip_idx = int(clip.get("clip_idx"))
        except Exception:
            continue

        try:
            if mcp_db.check_upload_exists(job_id, clip_idx):
                continue
        except Exception:
            pass

        moment = clip.get("moment") if isinstance(clip, dict) else {}
        title = ""
        if isinstance(moment, dict):
            title = _sanitize_short_title(str(moment.get("candidate_title") or ""), source_title)

        try:
            row = mcp_db.enqueue_upload(job_id, clip_idx, title=title, privacy=privacy)
            try:
                if state is not None:
                    _persist_feature_history_for_clip(mcp_db, row, job_id, clip, state)
            except Exception as e:
                logger.warning(f"Failed to persist feature history for queued clip {clip_idx}: {e}")
            queued.append({
                "clip_idx": clip_idx,
                "title": title,
                "queue_status": row.get("status", "QUEUED"),
            })
        except Exception as e:
            logger.warning(f"Failed to queue clip {clip_idx} for later upload: {e}")

    if queued:
        logger.info(f"📦 Deferred upload queue: {len(queued)} clip(s) queued ({reason})")
    return queued


def _daily_upload_budget(config: dict) -> dict:
    """Return current daily upload budget including pending ready inventory."""
    budget = {
        "target": 0,
        "uploaded": 0,
        "pending": 0,
        "remaining": None,
    }
    try:
        from bmad_mcp import db as mcp_db

        quota = mcp_db.get_daily_quota()
        uploaded = int((quota or {}).get("uploaded_count") or 0)
        pending = len(mcp_db.list_pending_uploads(limit=1000) or [])
        try:
            desired_target = int((config.get("youtube", {}) or {}).get("daily_quota_target") or 0)
        except Exception:
            desired_target = 0
        target = desired_target if desired_target > 0 else int((quota or {}).get("target") or 0)
        remaining = None
        if target > 0:
            remaining = max(0, int(target) - int(uploaded) - int(pending))
        budget.update({
            "target": int(target or 0),
            "uploaded": int(uploaded),
            "pending": int(pending),
            "remaining": remaining,
        })
    except Exception:
        pass
    return budget


def _should_stop_multiclip_processing(ready_count: int, budget: dict) -> bool:
    """Stop once ready clips satisfy the remaining daily intake budget."""
    try:
        remaining = budget.get("remaining")
    except Exception:
        remaining = None
    if remaining is None:
        return False
    if int(remaining) <= 0:
        return True
    return int(ready_count) >= int(remaining)

def upload_approved_clips(job_id, config):
    """
    Upload approved clips to YouTube.
    Called after user approves job.
    """
    logger = logging.getLogger(__name__)
    job_dir = Path(config['paths']['output_dir']) / job_id
    state_mgr = StateManager(job_dir)
    state = state_mgr.load()

    # Stamp active research policy/version for downstream impact attribution.
    try:
        if state.get("stages", {}).get("POLICY_CONTEXT", {}).get("status") != "DONE":
            from modules.research_governance import get_active_policy_context
            state_mgr.update_stage("POLICY_CONTEXT", "DONE", get_active_policy_context())
    except Exception as e:
        logger.warning(f"Failed to stamp policy context (fail-open): {e}")

    def _write_readiness_summary_safe():
        try:
            from modules.readiness_summary import generate_job_readiness
            generate_job_readiness(job_dir=job_dir, config=config, write_artifact=True)
        except Exception as e:
            logger.warning(f"Failed to write readiness summary: {e}")

    def _set_job_status_safe(status):
        try:
            state_mgr.set_status(status)
        except Exception as e:
            logger.warning(f"Failed setting job status '{status}': {e}")

    def _write_readiness_summary_safe():
        try:
            from modules.readiness_summary import generate_job_readiness
            generate_job_readiness(job_dir=job_dir, config=config, write_artifact=True)
        except Exception as e:
            logger.warning(f"Failed to write readiness summary: {e}")

    def _set_job_status_safe(status):
        try:
            state_mgr.set_status(status)
        except Exception as e:
            logger.warning(f"Failed setting job status '{status}': {e}")

    source_title = _get_source_title_from_state(state)

    # HARD safety: block uploads for non-whitelisted / short / low-res sources
    try:
        from modules.source_guard import validate_source

        ok, reason = validate_source(job_dir, config)
        if not ok:
            logger.warning(f"⛔ Source rejected by policy ({reason}). Skipping upload for {job_id}.")
            state_mgr.update_stage("UPLOAD", "SKIPPED", {
                'uploaded_count': 0,
                'videos': [],
                'timestamp': time.time(),
                'reason': f"Source rejected by policy: {reason}",
            })
            return []
    except Exception as e:
        logger.warning(f"Source policy check failed; proceeding with upload: {e}")

    # Check if job is approved
    approval_stage = state.get('stages', {}).get('APPROVAL', {})
    if approval_stage.get('status') != 'APPROVED':
        raise ValueError(f"Job {job_id} not approved for upload")
    
    # Get clips to upload
    all_clips = approval_stage.get('result', {}).get('clips', [])
    if not all_clips:
        raise ValueError(f"No clips found for job {job_id}")

    # Respect global upload enable flag, but keep clips queued for later schedule run.
    if not config.get('youtube', {}).get('enabled', False):
        logger.warning(f"⛔ YouTube uploads disabled in config. Deferring upload for {job_id}.")
        queued = _enqueue_pending_uploads(
            job_id,
            all_clips,
            config,
            reason="youtube_disabled",
            source_title=source_title,
        )
        state_mgr.update_stage("UPLOAD", "QUEUED", {
            'uploaded_count': 0,
            'queued_count': len(queued),
            'queued': queued,
            'videos': [],
            'timestamp': time.time(),
            'reason': "YouTube uploads disabled in config",
        })
        return []

    # Enforce daily upload quota (hard safety stop)
    try:
        from bmad_mcp import db as mcp_db
        # Sync target from config (so Telegram/REST uploads don't depend on cron health_check)
        try:
            desired_target = int((config.get('youtube', {}) or {}).get('daily_quota_target') or 0)
        except Exception:
            desired_target = 0
        if desired_target > 0:
            try:
                mcp_db.set_daily_quota_target(desired_target)
            except Exception:
                pass

        quota = mcp_db.get_daily_quota()
        uploaded = int(quota.get('uploaded_count') or 0)
        target = desired_target if desired_target > 0 else int(quota.get('target') or 0)
        if target > 0 and uploaded >= target:
            logger.warning(f"⛔ Daily upload quota reached ({uploaded}/{target}). Deferring upload for {job_id}.")
            queued = _enqueue_pending_uploads(
                job_id,
                all_clips,
                config,
                reason="quota_reached",
                source_title=source_title,
            )
            state_mgr.update_stage("UPLOAD", "QUEUED", {
                'uploaded_count': 0,
                'queued_count': len(queued),
                'queued': queued,
                'videos': [],
                'timestamp': time.time(),
                'reason': f"Daily upload quota reached: {uploaded}/{target}",
            })
            return []
    except Exception as e:
        logger.warning(f"Quota check failed; proceeding with upload: {e}")
    
    # Filter by user selection if present
    approved_list = approval_stage.get('result', {}).get('approved_list')
    if approved_list:
        logger.info(f"🎯 Filtering upload to user-selected clips: {approved_list}")
        clips = [c for c in all_clips if c['clip_idx'] in approved_list]
        if not clips:
             logger.warning("⚠️ User selection resulted in 0 clips to upload!")
    else:
        clips = all_clips

    strict_hard_cap = _strict_mode_hard_cap(config)
    clips, dropped_upload_input = _apply_clip_cap(clips, strict_hard_cap)
    if dropped_upload_input > 0:
        logger.warning(
            f"⛑️ Strict mode hard cap applied before upload stage: kept={len(clips)} dropped={dropped_upload_input}"
        )

    # Hard gate: every uploaded clip must have HOOK_VALIDATE + INTRO done.
    hook_intro_blocked = []
    clips, hook_intro_blocked = _filter_clips_by_hook_intro_stage(state, clips, config)
    if hook_intro_blocked:
        logger.info(f"⛔ Hook/Intro required gate blocked {len(hook_intro_blocked)} clip(s): {hook_intro_blocked[:3]}")
    if not clips:
        state_mgr.update_stage("UPLOAD", "SKIPPED", {
            'uploaded_count': 0,
            'videos': [],
            'timestamp': time.time(),
            'reason': "All approved clips failed required hook+intro gate",
            'blocked': hook_intro_blocked,
        })
        return []

    # STRICT pre-upload text quality gate (proxy retention + context)
    gated_out = []
    try:
        from modules.upload_quality_gate import gate_clip_list
        clips, gated_out = gate_clip_list(job_dir, clips, config=config)
        if gated_out:
            logger.info(f"⛔ Upload gate blocked {len(gated_out)} clip(s): {gated_out[:3]}")
    except Exception:
        pass

    if not clips:
        state_mgr.update_stage("UPLOAD", "SKIPPED", {
            'uploaded_count': 0,
            'videos': [],
            'timestamp': time.time(),
            'reason': "All approved clips failed strict text quality gate",
            'blocked': gated_out,
        })
        return []

    logger.info(f"🚀 Uploading {len(clips)} approved clips to YouTube...")
    
    # Import uploader
    from modules.youtube_uploader import YouTubeUploader, generate_seo_metadata
    from modules.telegram_bot import TelegramApprovalBot # Ensure this is available

    # Initialize Telegram Bot for Status Updates
    tg_config = config.get("telegram", {})
    tg_bot = None
    if tg_config.get("enabled") and tg_config.get("bot_token") and tg_config.get("chat_id"):
        try:
             tg_bot = TelegramApprovalBot(tg_config["bot_token"], tg_config["chat_id"])
             tg_bot.send_message(f"🚀 **Starting Upload to YouTube**\nJob: `{job_id}`\nUploading {len(clips)} clips...")
        except Exception as e:
             logger.warning(f"Failed to init Telegram for upload status: {e}")

    active_profile = config.get('youtube', {}).get('active_profile', 'default')
    uploader = YouTubeUploader(config, profile=active_profile)
    
    # Check authentication
    if not uploader.is_authenticated():
        raise ValueError("YouTube uploader not authenticated. Please configure OAuth credentials.")
    
    # Get provider for SEO generation
    provider_name = config.get('settings', {}).get('moment_selection', {}).get('provider', 'groq')
    from modules.legacy.llm_provider import get_provider
    provider = get_provider({'moment_selection': {'provider': provider_name}})
    
    uploaded_videos = []
    held_clips = []
    stop_reason = None
    deferred_clips = []
    for i, clip in enumerate(clips):
        config = _refresh_live_runtime_controls(config)

        try:
            from bmad_mcp import db as mcp_db
            blocker = _get_upload_blocker_state(mcp_db)
            if blocker:
                logger.warning(f"⛔ Upload blocker active ({blocker['status']}). Stopping further uploads for {job_id}.")
                stop_reason = str(blocker.get("reason") or blocker.get("status") or "Upload blocked")
                deferred_clips = clips[i:]
                break
        except Exception:
            pass

        # Stop mid-run if quota is reached
        try:
            from bmad_mcp import db as mcp_db
            quota = mcp_db.get_daily_quota()
            uploaded = int(quota.get('uploaded_count') or 0)
            try:
                desired_target = int((config.get('youtube', {}) or {}).get('daily_quota_target') or 0)
            except Exception:
                desired_target = 0
            target = desired_target if desired_target > 0 else int(quota.get('target') or 0)
            if target > 0 and uploaded >= target:
                logger.warning(f"⛔ Daily upload quota reached ({uploaded}/{target}). Stopping further uploads for {job_id}.")
                stop_reason = f"Daily upload quota reached: {uploaded}/{target}"
                deferred_clips = clips[i:]
                break

            # Enforce upload schedule windows when configured.
            try:
                from bmad_mcp.tools.upload import _schedule_window_check

                schedule_cfg = (config.get('youtube', {}) or {}).get('upload_schedule', {}) or {}
                sched = _schedule_window_check(schedule_cfg, uploaded_count=uploaded, daily_target=target)
                if not sched.get('allowed'):
                    reason = str(sched.get('reason') or 'Outside upload window')
                    logger.warning(
                        f"⏰ Outside upload window. {reason} "
                        f"next={sched.get('next_window_start')}->{sched.get('next_window_end')}"
                    )
                    stop_reason = reason
                    deferred_clips = clips[i:]
                    break
            except Exception as e:
                logger.warning(f"Schedule window check failed in runner; proceeding: {e}")
        except Exception:
            pass

        clip_idx = clip['clip_idx']

        # Idempotency: if this clip was already uploaded, skip.
        try:
            from bmad_mcp import db as mcp_db
            if mcp_db.check_upload_exists(job_id, int(clip_idx)):
                logger.info(f"⏭️ Clip {clip_idx} already uploaded for {job_id}; skipping")
                continue
        except Exception:
            pass
        clip_path = Path(clip['path'])
        moment_data = clip.get('moment', {})

        # Enforce upload cooldown based on last SUCCESSFUL upload
        try:
            min_interval = int((config.get('youtube', {}) or {}).get('min_upload_interval_sec') or 0)
        except Exception:
            min_interval = 0
        try:
            from bmad_mcp import db as mcp_db
            cd = mcp_db.is_upload_cooldown_active(min_interval)
            if cd.get('active'):
                logger.warning(f"⏳ Upload cooldown active (remaining {cd.get('remaining_sec')}s). Stopping further uploads for {job_id}.")
                stop_reason = f"Upload cooldown active ({cd.get('remaining_sec')}s remaining)"
                deferred_clips = clips[i:]
                break
        except Exception as e:
            logger.warning(f"Cooldown check failed; proceeding: {e}")
        
        if not clip_path.exists():
            logger.warning(f"Clip {clip_idx} not found: {clip_path}")
            continue
        
        # Generate SEO metadata (model-only; no transcript/manual fallback)
        transcript_text = moment_data.get('transcript', '')
        seed_title = str(moment_data.get('candidate_title') or '').strip()
        seo = generate_seo_metadata(
            provider,
            source_title or "",
            transcript_text,
            config.get('settings', {}).get('moment_selection', {}).get('content_type', 'general'),
            config=config,
            seed_title=seed_title,
        )
        if not seo.get('ok'):
            logger.warning(f"⏸️ Model metadata blocked clip {clip_idx}: {seo.get('error')}")
            try:
                from bmad_mcp import db as mcp_db
                privacy = config.get('youtube', {}).get('privacy_status', 'private')
                upload_row = mcp_db.enqueue_upload(job_id, int(clip_idx), title=str(seed_title or ''), privacy=str(privacy))
                _persist_feature_history_for_clip(mcp_db, upload_row, job_id, clip, state)
                mcp_db.update_upload_status(job_id, int(clip_idx), 'HOLD')
            except Exception as e:
                logger.warning(f"Failed to persist HOLD status for clip {clip_idx}: {e}")
            held_clips.append({
                'clip_idx': clip_idx,
                'title_seed': seed_title,
                'reason': seo.get('error'),
            })
            continue
        
        # Upload
        logger.info(f"📤 Uploading clip {clip_idx}...")
        result = uploader.upload_video(
            video_path=str(clip_path),
            title=seo['title'],
            description=seo['description'],
            tags=seo['tags'],
            privacy_status=config.get('youtube', {}).get('privacy_status', 'private')
        )
        
        if result['success']:
            uploaded_videos.append({
                'clip_idx': clip_idx,
                'video_id': result['video_id'],
                'url': result['url'],
                'title': seo['title']
            })
            logger.info(f"✅ Clip {clip_idx} uploaded: {result['url']}")

            # Record upload in BMAD MCP DB for idempotency/quota tracking.
            try:
                from bmad_mcp import db as mcp_db
                privacy = config.get('youtube', {}).get('privacy_status', 'private')
                upload_row = mcp_db.record_upload(job_id, int(clip_idx), str(result['video_id']), str(seo.get('title') or ''), str(privacy))
                _persist_feature_history_for_clip(mcp_db, upload_row, job_id, clip, state)
                mcp_db.increment_upload_count()
            except Exception as e:
                logger.warning(f"Failed to record upload in MCP DB: {e}")

            if tg_bot:
                tg_bot.send_message(f"✅ **Clip {clip_idx} Uploaded**\nTitle: `{seo['title']}`\n🔗 [Watch Video]({result['url']})")
        else:
            logger.error(f"❌ Clip {clip_idx} upload failed: {result.get('error')}")
            try:
                from bmad_mcp import db as mcp_db
                blocker = _get_upload_blocker_state(mcp_db)
                if blocker:
                    logger.warning(f"⛔ Upload blocker raised after clip {clip_idx} failure ({blocker['status']}). Deferring remaining clips.")
                    stop_reason = str(blocker.get("reason") or blocker.get("status") or result.get("error") or "Upload blocked")
                    deferred_clips = clips[i:]
                    break
            except Exception:
                pass
    
    queued = []
    if stop_reason and deferred_clips:
        queued = _enqueue_pending_uploads(
            job_id,
            deferred_clips,
            config,
            reason=stop_reason,
            source_title=source_title,
            state=state,
        )

    # Save upload results
    if len(uploaded_videos) == 0 and stop_reason:
        status = "QUEUED" if queued else "SKIPPED"
        state_mgr.update_stage("UPLOAD", status, {
            'uploaded_count': 0,
            'queued_count': len(queued),
            'held_count': len(held_clips),
            'held': held_clips,
            'queued': queued,
            'videos': [],
            'timestamp': time.time(),
            'reason': stop_reason,
        })
    elif len(uploaded_videos) == 0 and held_clips:
        state_mgr.update_stage("UPLOAD", "HOLD", {
            'uploaded_count': 0,
            'queued_count': len(queued),
            'held_count': len(held_clips),
            'held': held_clips,
            'queued': queued,
            'videos': [],
            'timestamp': time.time(),
            'reason': 'All upload metadata candidates were held by model review',
        })
    else:
        state_mgr.update_stage("UPLOAD", "DONE", {
            'uploaded_count': len(uploaded_videos),
            'queued_count': len(queued),
            'held_count': len(held_clips),
            'held': held_clips,
            'queued': queued,
            'videos': uploaded_videos,
            'timestamp': time.time(),
            'deferred_reason': stop_reason,
        })
    
    logger.info(f"✨ Upload complete: {len(uploaded_videos)}/{len(clips)} clips uploaded")
    if tg_bot:
         tg_bot.send_message(
             f"🏁 **All Uploads Finished!**\n"
             f"Successful: {len(uploaded_videos)}/{len(clips)}\n"
             f"Deferred: {len(queued)}"
         )
    return uploaded_videos


def resume_job_upload(job_id, config):
    """
    Resume a job from WAITING_APPROVAL state and proceed to upload.
    """
    job_dir = Path(config["paths"]["output_dir"]) / job_id
    if not job_dir.exists():
        return False, "Job directory not found"
        
    logger = setup_logger(job_id, job_dir / "job.log")
    logger.info(f"⏯️ Resuming Job {job_id} for Upload...")
    
    state_mgr = StateManager(job_dir)
    state = state_mgr.load()

    source_title = _get_source_title_from_state(state)
    
    # Verify State
    if state["stages"].get("APPROVAL", {}).get("status") != "WAITING":
        return False, "Job is not waiting for approval"

    try:
        # Load clips info
        moment_result = state["stages"].get("MOMENT_SELECTION", {}).get("result", {})
        extracted_clips = moment_result.get("clips", [])
        strict_hard_cap = _strict_mode_hard_cap(config)
        extracted_clips, dropped_resume = _apply_clip_cap(extracted_clips, strict_hard_cap)
        if dropped_resume > 0:
            logger.warning(
                f"⛑️ Strict mode hard cap applied in resume path: kept={len(extracted_clips)} dropped={dropped_resume}"
            )
        
        # If single clip legacy mode (shouldn't happen with new pipeline but safe to have)
        if not extracted_clips:
            # Single clip logic... (omitted for brevity as we use multi-clip)
            pass

        # Process uploads for all clips
        from modules.youtube_uploader import YouTubeUploader, generate_seo_metadata
        # Need provider for SEO? 
        # Provider is not stored in state... fallback to Local or re-instantiate based on config
        provider = LocalProvider() 
        
        for clip_data in extracted_clips:
            clip_idx = clip_data['clip_idx']
            upload_key = f"UPLOAD_{clip_idx}"
            
            # Skip if already done
            if state["stages"].get(upload_key, {}).get("status") == "DONE":
                continue
                
            logger.info(f"🚀 Uploading (clip {clip_idx})...")
            
            active_profile = config.get("youtube", {}).get("active_profile", "default")
            uploader = YouTubeUploader(config, profile=active_profile)
            
            if not uploader.is_authenticated():
                 return False, "YouTube Uploader not authenticated"
            
            # Re-generate SEO or load from somewhere? 
            # We can re-generate using the transcript in clip_data
            moment_data = clip_data.get('moment', {})
            transcript_text = moment_data.get('transcript', '')
            
            seo = generate_seo_metadata(
                provider,
                source_title or "",
                transcript_text,
                config["settings"]["moment_selection"].get("content_type", "general"),
                config=config,
                seed_title=str(moment_data.get('candidate_title') or '').strip(),
            )
            if not seo.get('ok'):
                state_mgr.update_stage(upload_key, "HOLD", seo)
                logger.warning(f"Upload held for clip {clip_idx}: {seo.get('error')}")
                continue
            
            output_clip = job_dir / f"output_vertical_{clip_idx}.mp4"
            
            result = uploader.upload_video(
                video_path=str(output_clip),
                title=seo['title'],
                description=seo['description'],
                tags=seo['tags'],
                privacy_status=config["youtube"].get("privacy_status", "private")
            )
            
            if result['success']:
                state_mgr.update_stage(upload_key, "DONE", result)
                logger.info(f"✅ Upload Success: {result['url']}")
            else:
                logger.error(f"Upload Failed: {result.get('error')}")
                state_mgr.update_stage(upload_key, "FAILED", result.get('error'))
                return False, result.get('error')

        state_mgr.update_stage("APPROVAL", "APPROVED")
        return True, "Uploads completed"

    except Exception as e:
        logger.error(f"Resume failed: {e}")
        return False, str(e)


def _run_v2_pipeline_process(config, full_audio, job_dir, niche, llm_provider, result_queue):
    """
    Multiprocessing target for V2 pipeline. Must be at MODULE LEVEL (not inside run_job)
    so that 'spawn' context can pickle it.
    """
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        from modules.smart_pipeline_v2 import SmartPipelineV2
        # Recreate provider inside subprocess to avoid pickle issues (B2 fix)
        if llm_provider is None:
            try:
                from modules.legacy.llm_provider import get_provider
                llm_provider = get_provider(config)
            except Exception:
                pass  # Pipeline will use heuristic fallback
        pipeline = SmartPipelineV2(config, Path(full_audio).resolve(), Path(job_dir).resolve(), niche=niche)
        result = pipeline.run(llm_provider=llm_provider)
        result_queue.put(result)
    except Exception as e:
        result_queue.put({"success": False, "error": str(e)})


def run_job(url, job_id, config, status_callback=None, log_callback=None, log_file_override=None, niche="auto"):
    import sys
    import subprocess
    """
    Execute complete video processing pipeline with production-grade error handling.
    """
    # Security: Validate Job ID
    import re
    if not job_id or not re.match(r'^[a-zA-Z0-9_-]+$', job_id):
        logger = logging.getLogger("secure_runner")
        logger.error(f"Invalid job_id: {job_id}")
        return False

    # job_id is passed as argument
    job_dir = (Path(config["paths"]["output_dir"]) / job_id).resolve()
    job_dir.mkdir(parents=True, exist_ok=True)
    
    # Setup Job Logger
    from modules.utils import setup_logger, CallbackHandler
    log_path = Path(log_file_override) if log_file_override else job_dir / "job.log"
    logger = setup_logger(job_id, log_path)

    # Hardware monitor (fail-open)
    hw_monitor = None
    try:
        from modules.hardware_health import HardwareHealthMonitor

        hw_monitor = HardwareHealthMonitor(config=config, logger=logger)
        hw_monitor.start(
            job_id=job_id,
            job_run_dir=job_dir,
            metadata={"url": url, "niche": niche},
        )
    except Exception as e:
        logger.warning(f"[HW_MON] init failed (fail-open): {e}")

    def _hw_stage(stage_name: str):
        try:
            if hw_monitor:
                hw_monitor.set_stage(stage_name)
        except Exception:
            pass
    
    # Attach log callback if provided
    if log_callback:
        handler = CallbackHandler(log_callback)
        handler.setLevel(logging.INFO) # or DEBUG
        logger.addHandler(handler)
        # Also attach to 'modules' logger to capture subprocess logs
        logging.getLogger("modules").addHandler(handler)

    # Fix Bug #82: Insufficient URL Validation (Strict)
    if url:
        if not re.match(r'^https?://(www\.|m\.)?(youtube\.com|youtu\.be)/', url):
             logger.error(f"❌ Invalid URL format: {url}")
             raise ValueError("Invalid URL: Must be a valid YouTube URL")
        
    # Sanitize URL by removing control characters (Fix Bug #63 & #82 Re-check)
    safe_url = re.sub(r'[\x00-\x1F\x7F]', '', url) if url else "Unknown URL"
    logger.info(f"🚀 Starting Job {job_id}: {safe_url}")
    logger.info(f"DEBUG: run_job received niche={niche}")
    
    state_mgr = StateManager(job_dir)
    state = state_mgr.load()

    def _write_readiness_summary_safe():
        try:
            from modules.readiness_summary import generate_job_readiness
            generate_job_readiness(job_dir=job_dir, config=config, write_artifact=True)
        except Exception as e:
            logger.warning(f"Failed to write readiness summary: {e}")

    def _set_job_status_safe(status):
        try:
            state_mgr.set_status(status)
        except Exception as e:
            logger.warning(f"Failed setting job status '{status}': {e}")
    
    # Import Cancellation Utils
    from modules.utils import JobCancelledException, check_cancel, cleanup_interim_files
    
    try:
        check_cancel(job_dir)
        
        if status_callback: status_callback("Initializing...", 5)
        _hw_stage("INITIALIZING")
        # --- 1. Downloader ---
        if state_mgr.load()["stages"].get("DOWNLOAD", {}).get("status") != "DONE":
            _hw_stage("DOWNLOAD")
            check_cancel(job_dir)
            if status_callback: status_callback("Downloading Video...", 10)
            try:
                dl_provider = config.get("downloader", {}).get("provider", "auto")
                try:
                    min_h = int((config.get("settings", {}) or {}).get("download", {}).get("min_height", 720) or 720)
                except Exception:
                    min_h = 720
                info = download_video(
                     url,
                     job_dir,
                     max_retries=config["settings"]["max_retries"],
                     job_logger=logger,
                     provider=dl_provider,
                     min_height=min_h,
                 )

                # HARD safety: reject non-whitelisted channels / short sources
                # NOTE: resolution is enforced by downloader_v2 (min_height) + upload-time source_guard.
                try:
                    src_cfg = (config.get("settings", {}) or {}).get("source", {}) or {}
                    allowed = src_cfg.get("allowed_channel_ids") or []
                    allowed = [str(x).strip() for x in allowed if str(x).strip()]
                    channel_id = str(info.get("channel_id") or "").strip()
                    if allowed:
                        if not channel_id:
                            raise ValueError("channel_id_unknown")
                        if channel_id not in allowed:
                            raise ValueError(f"channel_not_allowed:{channel_id}")

                    try:
                        min_dur = int(src_cfg.get("min_duration_sec") or 0)
                    except Exception:
                        min_dur = 0
                    if min_dur > 0:
                        try:
                            dur = int(info.get("duration") or 0)
                        except Exception:
                            dur = 0
                        if dur and dur < min_dur:
                            raise ValueError(f"duration_too_short:{dur}<{min_dur}")
                except Exception as guard_err:
                    logger.error(f"Source rejected by policy: {guard_err}")
                    state_mgr.update_stage("DOWNLOAD", "FAILED", str(guard_err))
                    return False
                
                # Fix Bug #88: Log Injection in Titles
                safe_title = re.sub(r'[\x00-\x1F\x7F]', '', info.get("title", "Unknown"))
                info["title"] = safe_title
                
                # Save complete metadata for UI history
                state_mgr.update_stage("DOWNLOAD", "DONE", {
                     "title": safe_title,
                     "uploader": info.get("uploader", info.get("channel", "Unknown")),
                     "channel": info.get("channel", info.get("uploader", "Unknown")),
                     "channel_id": info.get("channel_id"),
                     "duration": info.get("duration"),
                 })
            except Exception as e:
                logger.error(f"Download failed: {e}")
                state_mgr.update_stage("DOWNLOAD", "FAILED", str(e))
                return False
        else:
            logger.info("⏭️ Download skipped (Done)")

        video_path = job_dir / "input.mp4"
        check_cancel(job_dir)
        
        # --- 1.5 MOMENT SELECTION (v2.5) ---
        moment_cfg = config.get("settings", {}).get("moment_selection", {})
        # Backwards compatibility: check ai_clipping if moment_selection not present
        ai_clip_cfg = config.get("settings", {}).get("ai_clipping", {})
        
        use_moment_selection = moment_cfg.get("enabled", False)
        
        # --- Stage 4: Moment Selection ---
        if status_callback: status_callback("Analyzing Content (AI)...", 45)
        if state_mgr.load()["stages"].get("MOMENT_SELECTION", {}).get("status") != "DONE":
                 check_cancel(job_dir)
                 logger.info("🧠 Moment Selection Enabled: Running 2-Stage Pipeline...")
                 
                 # A. Extract Audio (Full)
                 _hw_stage("MOMENT_SELECTION")
                 full_audio = job_dir / "audio_full.wav"
                 if not full_audio.exists():
                     check_cancel(job_dir)
                     extract_audio(video_path, full_audio)
                 
                 # === CHECK SMART MODE ===
                 smart_config = config.get("settings", {}).get("smart_mode", {})
                 use_smart_mode = smart_config.get("enabled", False)
                 default_mode = smart_config.get("default_mode", "legacy")
                 
                 ranked_moments = [] # Initialize for scope
                 method_used = "legacy"
                 v2_success = False
                 niche_meta_result = {}
                 
                 # === SMART V2 (Text-First) ===
                 v2_config = config.get("settings", {}).get("smart_v2", {})
                 if v2_config.get("enabled", False):
                      logger.info("=" * 80)
                      logger.info("🚀 SMART PIPELINE V2 ENABLED (Text-First)")
                      logger.info("=" * 80)
                      
                      try:
                          from modules.smart_pipeline_v2 import SmartPipelineV2
                          from modules.legacy.llm_provider import get_provider
                          
                          def v2_progress(msg, pct):
                              if status_callback: status_callback(f"[V2] {msg}", pct)
                              
                          llm_provider = get_provider(config)
                          if not llm_provider.validate_connection():
                              logger.warning("⚠️ LLM Provider connection failed. V2 Reranker might use heuristics.")
                          # Run smart pipeline V2 in a separate process to isolate Windows CTranslate2 GC crashes
                          # Allow disabling multiprocessing for tests.
                          use_mp = bool(v2_config.get('use_multiprocessing', True))
                          if str(os.environ.get('BMAD_V2_NO_MP', '')).lower() in ('1', 'true', 'yes'):
                              use_mp = False

                          if not use_mp:
                               logger.info("🧪 V2 multiprocessing disabled; running in-process")
                               pipeline = SmartPipelineV2(config, full_audio, job_dir, niche=niche)
                               result = pipeline.run(progress_callback=v2_progress, llm_provider=None)
                          else:
                              print("DEBUG-TRACE: ABOUT TO CALL PIPELINE.RUN() VIA MULTIPROCESSING", flush=True)
                              import multiprocessing
                              import queue
                              import time

                              ctx = multiprocessing.get_context('spawn')
                              result_queue = ctx.Queue()
                              p = ctx.Process(target=_run_v2_pipeline_process, args=(config, str(full_audio), str(job_dir), niche, None, result_queue))
                              p.start()

                              # Wait for process with periodic cancel checks
                              while p.is_alive():
                                  check_cancel(job_dir)
                                  time.sleep(1)

                                  if not result_queue.empty():
                                      break # Result is ready before process fully dies

                              p.join(timeout=5) # wait for graceful exit if possible

                              try:
                                  result = result_queue.get_nowait()
                              except queue.Empty:
                                  # Process died without returning (likely CTranslate2 crash)
                                  # Check if moments.json exists to salvage the run
                                  moments_salvage = Path(job_dir) / "moments.json"
                                  if moments_salvage.exists() and moments_salvage.stat().st_size > 50:
                                      logger.warning("⚠️ V2 Pipeline process crashed on exit, but moments.json exists. Salvaging.")
                                      result = {"success": True, "moments_path": str(moments_salvage), "stats": {"crash_recovery": True}}
                                  else:
                                      result = {"success": False, "error": "Process crashed without writing result"}

                          print(f"DEBUG-TRACE: PIPELINE.RUN() RETURNED! success={result.get('success')}", flush=True)
                          
                          if result.get('success'):
                              print("DEBUG-TRACE: LOGGING SUCCESS...", flush=True)
                              logger.info(f"✅ Smart V2 Pipeline Success! Stats: {result['stats']}")
                              niche_meta_result = result.get("niche_meta") if isinstance(result.get("niche_meta"), dict) else {}
                              
                              print("DEBUG-TRACE: PARSING MOMENTS...", flush=True)
                              moments_path = Path(result['moments_path'])
                              moments_json = json.loads(moments_path.read_text(encoding='utf-8'))
                              moments_data = moments_json.get('moments', []) if isinstance(moments_json, dict) else moments_json
                              
                              for m in moments_data:
                                  sig = m.get('llm_signals', [])
                                  if isinstance(sig, list):
                                      llm_signals = [str(x).strip() for x in sig if str(x).strip()]
                                  elif isinstance(sig, dict):
                                      llm_signals = [str(k).strip() for k, v in sig.items() if (float(v) > 0.0 if isinstance(v, (int, float)) else bool(v)) and str(k).strip()]
                                  elif sig:
                                      llm_signals = [str(sig).strip()]
                                  else:
                                      llm_signals = []

                                  ranked_moments.append({
                                      'start': m['start'],
                                      'end': m['end'],
                                      'score': float(m['score']) * 100,
                                      'reason': f"V2 Score: {m['score']}",
                                      'transcript': m['text'],
                                      'clip_id': m['index'],
                                      'hook_text': m.get('hook_text'),
                                      'hook_source': m.get('hook_source'),
                                      'llm_hook_score': m.get('llm_hook_score'),
                                      'llm_verdict': m.get('llm_verdict'),
                                      'llm_signals': llm_signals,
                                      'candidate_title': m.get('candidate_title'),
                                      'niche': m.get('niche', niche),
                                  })
                              
                              print("DEBUG-TRACE: MOMENTS PARSED SUCCESSFULLY", flush=True)
                              method_used = "smart_pipeline_v2"
                              transcript_data = {"segments": [], "skip_transcription": True}
                              use_smart_mode = False # Skip V1
                              v2_success = True
                              
                          else:
                              # Bug fix: Handle failure smoothly
                              if isinstance(result, dict) and result.get("success") == False:
                                  err_msg = result.get("error", "Unknown error")
                                  logger.error(f"❌ Smart V2 Pipeline Check Failed error: {err_msg}. Falling back to V1/Legacy.")
                                  result = None # Ensure result is None to trigger fallback
                              else:
                                  logger.error("❌ Smart V2 Pipeline Check Failed. Falling back to V1/Legacy.")
                               
                      except BaseException as e:
                          print(f"DEBUG-TRACE: BASE EXCEPTION CAUGHT CAUGHT CAUGHT!: {type(e)} {e}", flush=True)
                          logger.error(f"❌ Smart V2 BaseError: {e}", exc_info=True)
                          logger.warning("Falling back to V1/Legacy")

                 if use_smart_mode and default_mode == "smart":
                     logger.info("=" * 80)
                     logger.info("🚀 SMART MODE ENABLED - Using 6-Stage Pipeline")
                     logger.info("=" * 80)
                     
                     try:
                         from modules.legacy.smart_pipeline import SmartPipeline
                         
                         # Progress callback
                         def smart_progress(stage, total_stages, message):
                             logger.info(f"[Stage {stage}/{total_stages}] {message}")
                             if status_callback:
                                 progress = 45 + (stage / total_stages) * 40  # 45-85%
                                 status_callback(message, int(progress))
                         
                         # Run smart pipeline
                         pipeline = SmartPipeline(config, full_audio, niche=niche, job_id=job_id)
                         result = pipeline.run(progress_callback=smart_progress)
                         
                         if result['success']:
                             logger.info(f"✅ Smart pipeline complete in {result['stats']['total_time']/60:.1f} min")
                             
                             # Convert smart pipeline clips to standard format
                             ranked_moments = []
                             for idx, clip in enumerate(result['clips'][:5]):  # Top 5
                                 ranked_moments.append({
                                     'start': clip.get('start', 0),
                                     'end': clip.get('end', 0),
                                     'score': clip.get('metrics', {}).get('combined_score', 0.5) * 100,
                                     'reason': f"Smart Pipeline - Score: {clip.get('metrics', {}).get('combined_score', 0.5):.2f}",
                                     'transcript': clip.get('transcript', ''),
                                     'clip_id': idx + 1
                                 })
                             
                             method_used = "smart_pipeline_v1"
                             
                             # Skip full transcription below - already done in smart pipeline
                             transcript_data = {"segments": [], "skip_transcription": True}
                             
                         else:
                             logger.warning("Smart pipeline failed, falling back to legacy mode")
                             use_smart_mode = False  # Trigger fallback
                             v2_success = True
                             
                     except Exception as e:
                         logger.error(f"Smart pipeline error: {e}", exc_info=True)
                         logger.warning("Falling back to legacy transcription mode")
                         use_smart_mode = False
                         v2_success = True
                 
                 # === LEGACY MODE (if smart disabled or failed) ===
                 if (not use_smart_mode or default_mode == "legacy") and not v2_success:
                     logger.info("📝 LEGACY MODE - Full Transcription")
                     
                     # B. Transcribe (Full) - Ensure we get words
                     full_trans = job_dir / "transcript_full.json"
                     # Only reset if not V2 (preserve V2 skip flag)
                     if not v2_success:
                         transcript_data = {}
                     
                     # Phase 6: Video-First Optimization
                     m_cfg = config.get("settings", {}).get("moment_selection", {})
                     provider_name = m_cfg.get("provider", "local")
                     # Default to True for Gemini (Video-First)
                     video_first = m_cfg.get("video_first", True)
                     
                     skipped_transcription = False
                     if not v2_success and provider_name in ["gemini", "gemini_v2"] and video_first and Path(video_path).exists():
                          logger.info("🎥 Gemini Video-First Mode Active: Skipping local transcription")
                          skipped_transcription = True
                          transcript_data = {"segments": [], "skip_transcription": True}
                     
                     if not v2_success and not full_trans.exists() and not skipped_transcription:
                         check_cancel(job_dir)
                         # === SUBPROCESS ISOLATION (Windows Fix) ===
                         # We use subprocess to isolate the faster-whisper 0xC0000409 crash on exit.
                         # Even if it crashes at the end, as long as the JSON is written, we are good.
                         import subprocess

                         logger.info(f"🎙️ Starting transcription (subprocess isolation)...")
                         
                         # Fix Bug #99: Granular Progress Updates
                         state_mgr.update_stage("MOMENT_SELECTION", "RUNNING", {"step": "Transcribing Audio"})
                         
                         transcriber_script = Path(__file__).parent / "modules" / "legacy" / "transcriber.py"

                         cmd = [
                             sys.executable, 
                             str(transcriber_script),
                             str(full_audio),
                             "--model", config["settings"]["whisper_model"],
                             "--output", str(full_trans)
                         ]
                         
                         # Check cancel before subprocess
                         check_cancel(job_dir)
                         
                         # Run with check=False so we can handle exit codes manually
                         # On Windows, faster-whisper often exits with 0xC0000409 even on success
                         # CRITICAL: Force UTF-8 to prevent 'charmap' error on emojis
                         # Fix Bug #64: Undefined env variable
                         env = os.environ.copy()
                         env["PYTHONIOENCODING"] = "utf-8"
                         env["PYTHONUTF8"] = "1"

                         # === STAGE 2: TRANSCRIBE ===
                         # This block is for the full transcript, not individual clips.
                         # The original code had a single subprocess call.
                         # The new code introduces a YouTube transcript check first.

                         # Check YT
                         yt_found = False
                         try:
                              from modules.youtube_transcript import get_youtube_transcript, extract_video_id
                              vid = extract_video_id(url)
                              if vid:
                                  td = get_youtube_transcript(vid)
                                  if td:
                                      full_trans.write_text(json.dumps(td), encoding='utf-8')
                                      logger.info("⏭️ Used YouTube Transcript for full video.")
                                      yt_found = True
                                      # state_mgr.update_stage("TRANSCRIBE", "DONE") # This is for the main TRANSCRIBE stage, not MOMENT_SELECTION
                         except Exception as e:
                              logger.warning(f"YT Transcript check failed for full video: {e}")
                         
                         # Default result (Success if skipped)
                         result = ProcessResult(0, "Skipped", "")

                         if not yt_found:
                             logger.info("🎙️ Running Local Whisper (Chunked Mode) for full video...")
                             source_python = sys.executable
                             # Assuming BMAD_DIR is defined somewhere or can be derived.
                             # For now, let's assume the script is run from the project root or transcriber.py is in modules.
                             # The original code used `Path(__file__).parent / "modules" / "transcriber.py"` for the script path.
                             # Let's stick to that.
                             
                             cmd = [
                                 source_python, 
                                 str(transcriber_script),
                                 str(full_audio),
                                 "--model", config["settings"]["whisper_model"],
                                 "--output", str(full_trans),
                                 "--chunked" # Added --chunked for robustness
                             ]
                             
                             # Check cancel before subprocess
                             check_cancel(job_dir)

                             process = subprocess.Popen(
                                 cmd,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, # Merge for simple reading
                                 text=True,
                                 encoding='utf-8', 
                                 errors='replace',
                                 env=env, # Pass the environment variables
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
                             )
                             
                             # Store PID for cancellation kill
                             # This part needs to be adapted for the current context (job_dir, not BMAD_DIR)
                             job_pids = job_dir / "pids.json"
                             current_pids = []
                             if job_pids.exists(): current_pids = json.loads(job_pids.read_text())
                             current_pids.append(process.pid)
                             job_pids.write_text(json.dumps(current_pids))

                             while process.poll() is None:
                                 check_cancel(job_dir)
                                 time.sleep(0.5)
                             
                             stdout_txt, stderr_txt = process.communicate()
                             result = ProcessResult(process.returncode, stdout_txt, stderr_txt)
                         
                         if result.returncode != 0:
                             # Check if file exists anyway (Crash on Exit scenario)
                             if full_trans.exists() and full_trans.stat().st_size > 100:
                                 logger.warning(f"⚠️ Transcriber process crashed (Code {result.returncode}) but output file exists. Treating as SUCCESS.")
                             else:
                                 logger.error(f"❌ Transcription failed (Code {result.returncode}):\nSTDOUT: {result.stdout}\nSTDERR: {result.stderr}")
                                 raise Exception(f"Transcription failed with code {result.returncode}")
                         else:
                             logger.info("✅ Transcription subprocess completed successfully")

                         # Reload from file
                         if skipped_transcription:
                             logger.info("⏭️ Skipped loading transcript (Video-First mode)")
                         elif full_trans.exists():
                             transcript_data = json.loads(full_trans.read_text(encoding='utf-8'))
                         elif not yt_found: # Only raise if not YT and not skipped
                             raise Exception("Transcription failed: Output JSON not found")
                     elif not v2_success:
                        logger.info("📄 Loading existing transcript...")
                        transcript_data = json.loads(full_trans.read_text(encoding='utf-8'))
                 
                 check_cancel(job_dir)

                 # Skip moment selection if smart mode already handled it
                 if transcript_data.get("skip_transcription", False):
                     logger.info("⏭️ Skipping legacy moment selection (Smart pipeline completed)")
                     # ranked_moments already set by smart pipeline above
                 else:
                     # get flat words list
                     # get flat words list
                     logger.info("📊 Extracting word timestamps...")
                     all_words = []
                     if "segments" in transcript_data:
                         for seg in transcript_data["segments"]:
                              all_words.extend(seg.get("words", []))
                     logger.info(f"   Found {len(all_words)} words")
                     
                     # C. Local Pre-Filter
                     logger.info("  1️⃣ Running Local Pre-Filter (Loudness + Density)...")
                     state_mgr.update_stage("MOMENT_SELECTION", "RUNNING", {"step": "Analyzing Audio Features"})
                     
                     prefilter = LocalPreFilter(moment_cfg.get("prefilter", {}))
                     logger.info("     Analyzing audio patterns (this may take 1-2 min)...")
                     candidates = prefilter.prefilter(full_audio, all_words)
                     logger.info(f"     Generated {len(candidates)} candidates.")
                 
                 # D. AI Ranking (Provider Factory) or Semantic Analysis
                 if not transcript_data.get("skip_transcription", False):
                     logger.info("  2️⃣ Running AI Analzyer...")
                     state_mgr.update_stage("MOMENT_SELECTION", "RUNNING", {"step": "AI Content Ranking"})
                     check_cancel(job_dir)

                     try:
                         print(f"DEBUG: Calling get_provider with settings keys: {list(config.get('settings', {}).keys())}", flush=True)
                         # provider = get_provider(config["settings"])
                         # Manually instantiate for now if get_provider is flaky, but get_provider should be fixed.
                         # Using Config to decide provider
                         provider_name = config.get("settings", {}).get("moment_selection", {}).get("provider", "local")
                         if provider_name == "groq": provider = GroqProvider()
                         elif provider_name == "gemini": provider = GeminiProvider()
                         else: provider = LocalProvider()
                         
                         logger.info(f"     Using Provider: {provider.__class__.__name__}")
                         
                         # Check Mode
                         mode = config.get("settings", {}).get("moment_selection", {}).get("mode", "viral_pipeline") 
                         
                         check_cancel(job_dir)
                         
                         if mode == "viral_pipeline":
                             # === PRODUCTION VIRAL PIPELINE ===
                             logger.info("     🚀 Mode: Viral Pipeline (Multi-Stage)")
                             
                             detector = ViralClipDetector(config["settings"], provider)
                             
                             # Get segments from full transcript
                             segments = transcript_data.get("segments", [])
                             
                             # Determine genre ('auto' = let detector decide, or use explicit config)
                             content_type_setting = config.get("settings", {}).get("moment_selection", {}).get("content_type", "auto")
                             content_type = content_type_setting if content_type_setting != "auto" else "default"
                             
                             # Run Pipeline (Pass video_path for Video-First analysis)
                             viral_clips = detector.find_viral_clips(segments, genre=content_type, video_path=video_path)
                             
                             # Convert to standard format
                             ranked_moments = []
                             full_segments = transcript_data.get("segments", [])
                             
                             for c in viral_clips:
                                 # Refine boundaries (Snap to sentence)
                                 # Note: ClipCandidate times are already float, but let's ensure they match segment boundaries exactly if possible
                                 # The detector's stage 1 prompt asks for alignment, but LLMs drift.
                                 # Let's verify against segments.
                                 start_time = c.start_time
                                 end_time = c.end_time
                                 
                                 # Find nearest actual segment boundaries
                                 # (Simple nearest neighbor search)
                                 nearest_start_seg = min(full_segments, key=lambda s: abs(s.get('start', 0) - start_time)) if full_segments else None
                                 nearest_end_seg = min(full_segments, key=lambda s: abs(s.get('end', 0) - end_time)) if full_segments else None
                                 
                                 if nearest_start_seg and nearest_end_seg:
                                     # Snap if within 2 seconds deviation (otherwise trust LLM specific timestamp if intended)
                                     # Actually, stricter: trust nearest segment boundary to avoid audio cutoffs.
                                     start_time = nearest_start_seg.get('start', start_time)
                                     end_time = nearest_end_seg.get('end', end_time)
                                 
                                 ranked_moments.append({
                                     'start': start_time,
                                     'end': end_time,
                                     'score': c.scores.get('final_score', 0),
                                     'reason': f"{c.reasoning.get('why_viral', 'High Viral Potential')} (H:{c.scores.get('duration_zone')})",
                                     'transcript': c.transcript_text,
                                     'clip_id': c.clip_id
                                 })
                             
                             method_used = "viral_pipeline_v1"

                         elif mode == "semantic":
                             # === FREWILL MODE ===
                             logger.info("     🧠 Mode: Semantic Segmentation (True Freewill)")
                             full_text_with_timestamps = ""
                             for seg in transcript_data.get("segments", []):
                                 start = seg.get('start', 0)
                                 end = seg.get('end', 0)
                                 text = seg.get('text', '').strip()
                                 full_text_with_timestamps += f"[{start:.1f}s - {end:.1f}s] {text}\n"
                                 
                             ranked_moments = provider.get_semantic_segments(full_text_with_timestamps, config["settings"])
                             method_used = f"{provider_name}_semantic"
                         else:
                             # === LEGACY RANKING MODE ===
                             logger.info("     📊 Mode: Candidate Ranking (Sliding Window)")
                             print("DEBUG: Calling get_ranked_moments...", flush=True)
                             ranked_moments = provider.get_ranked_moments(candidates, config["settings"])
                             method_used = f"{provider_name}_ranking"
                         
                         top_score = ranked_moments[0]['score'] if ranked_moments else 0
                         logger.info(f"     Top Moment Score: {top_score}")
                         
                     except Exception as e:
                         logger.error(f"AI Analysis failed: {e}")
                         # Fix #1: Fallback to pre-filter results
                         logger.warning("⚠️ AI failed. Using pre-filter results (candidates) as fallback.")
                         ranked_moments = [
                             {**c, 'score': 50, 'reason': f'Fallback (Error: {str(e)})'} for c in candidates
                         ]
                         method_used = "fallback_prefilter"
                 
                 check_cancel(job_dir)

                 # Save Artifact ONLY if V2 didn't already save it
                 if not v2_success:
                     moments_file = job_dir / "moments.json"
                     moments_file.write_text(json.dumps({
                         "method": method_used,
                         "moments": ranked_moments
                     }, indent=2), encoding='utf-8')
                 
                 # === MULTI-CLIP GENERATION ===
                 if ranked_moments:
                     # --- packaging_v2: Insertion Point 1 — Start-Point Optimizer ---
                     # Runs before clip extraction so adjusted start times are used.
                     # All flags default OFF; fail_open=true so any exception is non-fatal.
                     try:
                         from modules.packaging_v2 import PackagingV2Orchestrator as _PV2Orch
                         _pv2_orch = _PV2Orch(config, job_dir, state_mgr)
                         if _pv2_orch.settings.start_optimizer_enabled:
                             # Load allowed_cuts from state (set by gemini_reranker) or fallback []
                             _allowed_cuts: list = []
                             try:
                                 _reranker_state = (state_mgr.load().get("stages") or {}).get(
                                     "GEMINI_RERANKER", {}
                                 )
                                 _allowed_cuts = list(
                                     (_reranker_state.get("result") or {}).get("allowed_cuts", [])
                                 )
                             except Exception:
                                 pass
                             ranked_moments = _pv2_orch.optimize_start_points(
                                 ranked_moments, _allowed_cuts, str(job_id)
                             )
                     except Exception as _pv2_exc:
                         logger.warning(f"[packaging_v2] IP1 exception (fail_open): {_pv2_exc}")
                         _pv2_orch = None
                     # --- end packaging_v2 IP1 ---

                     from modules.multi_clip_generator import generate_multi_clips

                     strict_hard_cap = _strict_mode_hard_cap(config)
                     dropped_ranked = 0
                     ranked_moments, dropped_ranked = _apply_clip_cap(ranked_moments, strict_hard_cap)
                     if dropped_ranked > 0:
                         logger.warning(
                             f"⛑️ Strict mode hard cap applied at ranking: kept={len(ranked_moments)} dropped={dropped_ranked}"
                         )

                     # Respect configured cap. Support both keys:
                     # - output.clips_per_video (runtime override path)
                     # - output.max_clips_per_video (existing config key)
                     _out_cfg = moment_cfg.get("output", {}) if isinstance(moment_cfg.get("output", {}), dict) else {}
                     _cfg_cpv = _out_cfg.get("clips_per_video")
                     if _cfg_cpv is None:
                         _cfg_cpv = _out_cfg.get("max_clips_per_video")
                     try:
                         clips_per_video = int(_cfg_cpv) if _cfg_cpv is not None else len(ranked_moments)
                     except Exception:
                         clips_per_video = len(ranked_moments)
                     if clips_per_video < 1:
                         clips_per_video = 1
                     if strict_hard_cap is not None:
                         clips_per_video = min(clips_per_video, int(strict_hard_cap))

                     # Generate multiple clip files
                     extracted_clips = generate_multi_clips(
                         job_dir=job_dir,
                         ranked_moments=ranked_moments,
                         clips_per_video=min(clips_per_video, len(ranked_moments)),
                         video_path=video_path,
                         logger=logger
                     )

                     dropped_extracted = 0
                     extracted_clips, dropped_extracted = _apply_clip_cap(extracted_clips, strict_hard_cap)
                     if dropped_extracted > 0:
                         logger.warning(
                             f"⛑️ Strict mode hard cap applied post-extract: kept={len(extracted_clips)} dropped={dropped_extracted}"
                         )

                     if not extracted_clips:
                         return _mark_no_moments_and_abort(
                             state_mgr,
                             logger,
                             "No clips extracted after transcript-based moment selection",
                             set_status=_set_job_status_safe,
                         )
                     else:
                         # Store clips info for downstream processing
                         state_mgr.update_stage("MOMENT_SELECTION", "DONE", {
                             'method': method_used,
                             'clips_count': len(extracted_clips),
                             'clips': extracted_clips,
                             'strict_mode': {
                                 'hard_cap': strict_hard_cap,
                                 'dropped_after_rank': dropped_ranked,
                                 'dropped_after_extract': dropped_extracted,
                             } if strict_hard_cap is not None else {},
                             'niche_meta': niche_meta_result if isinstance(niche_meta_result, dict) else {},
                         })

                         # Mark that we need to process multiple clips
                         # Downstream pipeline will detect this and handle accordingly
                         logger.info(f"✅ {len(extracted_clips)} clips ready for processing")
                         print(f"DEBUG-TRACE: ABOUT TO state_mgr.load()", flush=True)

                         # CRITICAL: Reload state so multi-clip detection works
                         state = state_mgr.load()
                         print(f"DEBUG-TRACE: DONE state_mgr.load() -> SUCCESS", flush=True)
                 else:
                     return _mark_no_moments_and_abort(
                         state_mgr,
                         logger,
                         "No transcript-worthy moments found",
                         set_status=_set_job_status_safe,
                     )
        
         
        # === MULTI-CLIP PROCESSING ===
        check_cancel(job_dir)
        # Check if we have extracted clips to process
        moment_result = state["stages"].get("MOMENT_SELECTION", {}).get("result") or {}
        extracted_clips = moment_result.get("clips", [])
        strict_hard_cap = _strict_mode_hard_cap(config)
        extracted_clips, dropped_reload = _apply_clip_cap(extracted_clips, strict_hard_cap)
        if dropped_reload > 0:
            logger.warning(
                f"⛑️ Strict mode hard cap applied before clip pipeline: kept={len(extracted_clips)} dropped={dropped_reload}"
            )
        
        if extracted_clips:
            logger.info(f"\n🎥 MULTI-CLIP MODE: Processing {len(extracted_clips)} clips")
            upload_budget = _daily_upload_budget(config)
            if upload_budget.get("target"):
                logger.info(
                    "🎯 Daily intake budget: "
                    f"target={upload_budget.get('target')} "
                    f"uploaded={upload_budget.get('uploaded')} "
                    f"pending={upload_budget.get('pending')} "
                    f"remaining={upload_budget.get('remaining')}"
                )
            if _should_stop_multiclip_processing(0, upload_budget):
                logger.info("⏹️ Daily target already covered by uploaded + pending ready inventory. Skipping clip processing.")
                state_mgr.update_stage("UPLOAD", "SKIPPED", {
                    "uploaded_count": 0,
                    "videos": [],
                    "timestamp": time.time(),
                    "reason": "Daily target already covered by uploaded + pending ready inventory",
                    "budget": upload_budget,
                })
                _set_job_status_safe("DONE")
                return True
            ready_upload_clips = []

            # Pre-render transcript grading (quality gate) runs only on top-K candidates.
            pre_grade_cfg = (((config.get("settings") or {}).get("pre_render_transcript_grade") or {}) if isinstance(config, dict) else {})
            pre_grade_enabled = bool(pre_grade_cfg.get("enabled", True))
            pre_grade_top_k = max(1, int(pre_grade_cfg.get("top_k") or 1))
            pre_grade_targets = set()
            if pre_grade_enabled:
                for _c in extracted_clips[:pre_grade_top_k]:
                    try:
                        pre_grade_targets.add(int(_c.get("clip_idx")))
                    except Exception:
                        continue
            
            # Process each clip through the full pipeline
            for clip_data in extracted_clips:
                check_cancel(job_dir)
                
                clip_idx = clip_data['clip_idx']
                clip_path = Path(clip_data['clipped_path'])
                
                if not clip_path.exists():
                    logger.error(f"❌ Clip {clip_idx} file missing!")
                    continue
                
                logger.info(f"\n{'='*60}")
                logger.info(f"🔧 PROCESSING CLIP {clip_idx}/{len(extracted_clips)}")
                logger.info(f"{'='*60}")
                
                # Define clip-specific paths
                audio_clip = job_dir / f"audio_{clip_idx}.wav"
                transcript_clip = job_dir / f"transcript_{clip_idx}.json"
                subs_clip = job_dir / f"subs_{clip_idx}.ass"
                output_clip = job_dir / f"output_vertical_{clip_idx}.mp4"
                
                # Fix #3: Max Duration Limit (300s / 5 min)
                # We need to check actual clip duration
                # Candidates usually have 'start' and 'end'
                # If nested in 'moment' (from multi_clip_generator), extract it
                c_start = clip_data.get('moment', {}).get('start') if 'moment' in clip_data else clip_data.get('start', 0)
                c_end = clip_data.get('moment', {}).get('end') if 'moment' in clip_data else clip_data.get('end', 0)
                
                clip_duration = c_end - c_start
                if clip_duration > 300:
                    logger.error(f"❌ Clip {clip_idx} duration ({clip_duration:.1f}s) exceeds limit (300s). SKIPPING.")
                    state_mgr.update_stage(f"TRANSCRIBE_{clip_idx}", "SKIPPED_TOO_LONG")
                    continue
                
                # 1. Audio Extract
                if state["stages"].get(f"AUDIO_EXTRACT_{clip_idx}", {}).get("status") != "DONE":
                    _hw_stage("AUDIO_EXTRACT")
                    try:
                        check_cancel(job_dir)
                        logger.info(f"🎵 Extracting audio (clip {clip_idx})...")
                        extract_audio(clip_path, audio_clip)
                        state_mgr.update_stage(f"AUDIO_EXTRACT_{clip_idx}", "DONE")
                    except JobCancelledException: raise
                    except Exception as e:
                        logger.error(f"Audio extract failed (clip {clip_idx}): {e}")
                        continue
                
                # 2. Transcribe
                # 2. Transcribe (Reusable Logic)
                if state["stages"].get(f"TRANSCRIBE_{clip_idx}", {}).get("status") != "DONE":
                    _hw_stage("TRANSCRIBE")
                    try:
                        check_cancel(job_dir)
                        logger.info(f"📝 Transcribing (clip {clip_idx})...")
                        
                        # Reuse Full Transcript if available
                        full_trans = job_dir / "transcript_full.json"
                        print(f"DEBUG: Checking full_trans: {full_trans} | Exists: {full_trans.exists()}")
                        if full_trans.exists():
                            logger.info(f"♻️ Reusing full transcript for clip {clip_idx}...")
                            try:
                                # Fix Bug: Define start/end from clip_data
                                clip_start = float(c_start)
                                clip_end = float(c_end)
                                
                                full_data = json.loads(full_trans.read_text(encoding='utf-8'))
                                clip_segments = []
                                
                                # Extract segments within range
                                # full_data is {'segments': [...], ...} or List[Dict] (if legacy)
                                # Our youtube_transcript.py returns {'segments': [...]}
                                segments_source = full_data.get('segments', []) if isinstance(full_data, dict) else full_data
                                
                                for seg in segments_source:
                                    # Check overlap
                                    seg_start = seg.get('start', 0)
                                    seg_end = seg.get('end', seg_start + seg.get('duration', 0))
                                    
                                    # If segment is effectively inside the clip window
                                    # Clip window is relative to full video: clip_start -> clip_end
                                    # Adjust timestamps to be relative to clip (start at 0)
                                    if seg_end > clip_start and seg_start < clip_end:
                                        new_seg = seg.copy()
                                        new_seg['start'] = max(0, seg_start - clip_start)
                                        new_seg['end'] = min(clip_end - clip_start, seg_end - clip_start)
                                        
                                        # Fix: Adjust word timestamps
                                        if 'words' in new_seg:
                                            new_words = []
                                            for w in new_seg['words']:
                                                w_start = float(w.get('start', 0))
                                                w_end = float(w.get('end', 0))
                                                # Check word overlap
                                                if w_end > clip_start and w_start < clip_end:
                                                    new_w = w.copy()
                                                    new_w['start'] = max(0, w_start - clip_start)
                                                    new_w['end'] = min(clip_end - clip_start, w_end - clip_start)
                                                    new_words.append(new_w)
                                            new_seg['words'] = new_words

                                        # Only keep if valid duration
                                        if new_seg['end'] - new_seg['start'] > 0.1:
                                            # Fix Overlap: Ensure new segment starts after previous ends
                                            if clip_segments:
                                                prev_end = clip_segments[-1]['end']
                                                if new_seg['start'] < prev_end:
                                                    new_seg['start'] = prev_end
                                                    # Adjust words if segment start moved
                                                    if 'words' in new_seg:
                                                        new_words_adjusted = []
                                                        for w in new_seg['words']:
                                                            if w['start'] < new_seg['start']:
                                                                w['start'] = new_seg['start']
                                                            if w['end'] <= w['start']:
                                                                w['end'] = w['start'] + 0.01 # Keep minimal duration
                                                            if w['end'] > w['start']:
                                                                new_words_adjusted.append(w)
                                                        new_seg['words'] = new_words_adjusted
                                            
                                            # Re-check duration after overlap fix
                                            if new_seg['end'] - new_seg['start'] > 0.1:
                                                clip_segments.append(new_seg)

                                clip_data_out = {"segments": clip_segments, "language": "id"}
                                transcript_clip.write_text(json.dumps(clip_data_out, indent=2), encoding='utf-8')
                                state_mgr.update_stage(f"TRANSCRIBE_{clip_idx}", "DONE")
                            except Exception as e:
                                logger.warning(f"Failed to slice full transcript: {e}. Falling back to Whisper.")

                        # Fallback to local whisper if slicing failed or transcript missing
                        if not transcript_clip.exists() or transcript_clip.stat().st_size == 0:
                            import subprocess
                            # Use transcriber.py instead of isolate_script (which might be missing)
                            transcriber_script = Path(__file__).parent / "modules" / "legacy" / "transcriber.py"
                            
                            cmd = [
                                sys.executable, str(transcriber_script),
                                str(audio_clip),
                                "--model", config["settings"]["whisper_model"],
                                "--output", str(transcript_clip)
                            ]
                            
                            env = os.environ.copy()
                            env["PYTHONIOENCODING"] = "utf-8"
                            
                            process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, encoding='utf-8')
                            while process.poll() is None:
                                try:
                                    check_cancel(job_dir)
                                except JobCancelledException:
                                    process.kill()
                                    try:
                                        process.wait(timeout=5)
                                    except subprocess.TimeoutExpired:
                                        process.kill()
                                    raise
                                time.sleep(0.5)
                        
                        if transcript_clip.exists() and transcript_clip.stat().st_size > 0:
                            state_mgr.update_stage(f"TRANSCRIBE_{clip_idx}", "DONE")
                        else:
                            logger.error(f"Transcription failed (clip {clip_idx})")
                            continue
                    except JobCancelledException: raise
                    except Exception as e:
                        print(f"DEBUG: Exception hit: {e}")
                        import traceback
                        traceback.print_exc()
                        logger.error(f"Transcription failed (clip {clip_idx}): {e}")
                        continue
                
                # 3. Pre-render transcript quality gate (OpenClaw)
                if pre_grade_enabled and clip_idx in pre_grade_targets:
                    stage_key = f"PRE_RENDER_QUALITY_{clip_idx}"
                    stage_status = (state_mgr.load().get("stages") or {}).get(stage_key, {}).get("status")
                    if stage_status != "DONE":
                        try:
                            check_cancel(job_dir)
                            logger.info(f"🧪 Pre-render transcript grade (clip {clip_idx})...")
                            from modules.transcript_pre_render_grade import (
                                grade_pre_render_transcript,
                                resolve_adjusted_range,
                            )

                            max_repicks = max(1, int(pre_grade_cfg.get("max_repicks") or 3))
                            max_boundary_adjustments = max(0, int(pre_grade_cfg.get("max_boundary_adjustments") or 1))
                            adjustments_used = 0
                            attempts = 0
                            final_grade = None
                            passed = False

                            while attempts < max_repicks:
                                attempts += 1
                                state_now = state_mgr.load()
                                source_title_clip = (
                                    ((state_now.get("stages") or {}).get("DOWNLOAD", {}) or {})
                                    .get("result", {})
                                    .get("title", "")
                                )
                                hook_hint = str(((clip_data.get("moment") or {}).get("hook_text") or "")).strip()
                                candidate_title = str(((clip_data.get("moment") or {}).get("candidate_title") or "")).strip()
                                final_grade = grade_pre_render_transcript(
                                    config=config,
                                    transcript_path=transcript_clip,
                                    source_title=str(source_title_clip or ""),
                                    candidate_title=candidate_title,
                                    hook_hint=hook_hint,
                                    clip_start=float(c_start or 0.0),
                                    clip_end=float(c_end or 0.0),
                                )
                                action = str(final_grade.get("suggested_action") or "SKIP").upper()

                                if bool(final_grade.get("pass")):
                                    passed = True
                                    break

                                if action == "REGEN_HOOK":
                                    # Pre-render stage should not block for hook regeneration request.
                                    final_grade["forced_proceed"] = True
                                    passed = True
                                    break

                                if action == "ADJUST_BOUNDARY" and adjustments_used < max_boundary_adjustments:
                                    # Safe-mode for now: record adjustment proposal but avoid in-place
                                    # boundary mutation here because this stage runs after transcription.
                                    # We fallback to repick/skip behavior to preserve consistency.
                                    _ = resolve_adjusted_range(
                                        transcript_path=transcript_clip,
                                        clip_start=float(c_start or 0.0),
                                        clip_end=float(c_end or 0.0),
                                        adjust_to_cutpoint_ids=final_grade.get("adjust_to_cutpoint_ids") or [],
                                    )
                                    final_grade["notes"] = (
                                        str(final_grade.get("notes") or "") + " | adjust_boundary_requested_safe_mode"
                                    ).strip(" |")

                                # REPICK/SKIP/failed ADJUST -> block this clip
                                break

                            if passed:
                                payload = dict(final_grade or {})
                                payload["attempts"] = int(attempts)
                                payload["boundary_adjustments_used"] = int(adjustments_used)
                                state_mgr.update_stage(stage_key, "DONE", payload)
                            else:
                                payload = dict(final_grade or {})
                                payload["attempts"] = int(attempts)
                                payload["boundary_adjustments_used"] = int(adjustments_used)
                                state_mgr.update_stage(stage_key, "FAILED", payload)
                                logger.warning(
                                    f"⛔ Pre-render transcript gate blocked clip {clip_idx}: "
                                    f"score={payload.get('score')} action={payload.get('suggested_action')} "
                                    f"reasons={payload.get('reasons')}"
                                )
                                continue
                        except JobCancelledException:
                            raise
                        except Exception as e:
                            fail_open = bool(pre_grade_cfg.get("fail_open", False))
                            payload = {"error": str(e), "pass": bool(fail_open), "fail_open": bool(fail_open)}
                            if fail_open:
                                state_mgr.update_stage(stage_key, "DONE", payload)
                                logger.warning(f"Pre-render transcript grade failed-open (clip {clip_idx}): {e}")
                            else:
                                state_mgr.update_stage(stage_key, "FAILED", payload)
                                logger.error(f"Pre-render transcript grade failed (clip {clip_idx}): {e}")
                                continue

                # --- packaging_v2: Insertion Point 2 — per-clip Keyword+Generator+Grader ---
                # Runs after transcript is ready, before subtitle so winner can inject hook hint.
                # All flags default OFF; fail_open=true so any exception is non-fatal.
                _pv2_winner = None
                try:
                    if '_pv2_orch' not in dir() or _pv2_orch is None:
                        from modules.packaging_v2 import PackagingV2Orchestrator as _PV2Orch
                        _pv2_orch = _PV2Orch(config, job_dir, state_mgr)
                    if _pv2_orch.settings.enabled:
                        _pv2_winner = _pv2_orch.process_clip(
                            clip_data=clip_data,
                            transcript_path=transcript_clip,
                            clip_idx=clip_idx,
                            job_id=str(job_id),
                            niche=str(niche or "auto"),
                        )
                        if _pv2_winner and _pv2_orch.settings.apply_to_subtitle_hint:
                            clip_data = dict(clip_data)
                            _moment_copy = dict(clip_data.get("moment") or {})
                            _moment_copy["hook_text"] = _pv2_winner.first_spoken_line
                            clip_data["moment"] = _moment_copy
                            logger.info(
                                f"[packaging_v2] clip {clip_idx}: hook_text_hint updated "
                                f"from winner variant {_pv2_winner.variant_id}"
                            )
                except Exception as _pv2_exc:
                    logger.warning(f"[packaging_v2] IP2 clip {clip_idx} exception (fail_open): {_pv2_exc}")
                # --- end packaging_v2 IP2 ---

                # 3. Subtitles
                if state["stages"].get(f"SUBTITLE_{clip_idx}", {}).get("status") != "DONE":
                    _hw_stage("SUBTITLE")
                    try:
                        check_cancel(job_dir)
                        logger.info(f"💬 Generating subtitles (clip {clip_idx})...")
                        sub_gen = SubtitleGenerator(config)
                        hook_text_hint = ((clip_data.get("moment") or {}).get("hook_text") or None)
                        sub_result = sub_gen.generate(
                            transcript_clip,
                            subs_clip,
                            hook_text_hint=hook_text_hint,
                            return_meta=True,
                        )
                        if bool((sub_result or {}).get("success")):
                            state_mgr.update_stage(f"SUBTITLE_{clip_idx}", "DONE", {
                                "hook_overlay_meta": (sub_result or {}).get("hook_overlay_meta"),
                                "hook_text_hint_used": bool(hook_text_hint),
                            })
                        else:
                            logger.error(f"Subtitle failed (clip {clip_idx})")
                            continue
                    except JobCancelledException:
                        raise
                    except Exception as e:
                        logger.error(f"Subtitle failed (clip {clip_idx}): {e}")
                        continue
                
                # 4. Audio Probe
                probe_clip = state["stages"].get(f"AUDIO_PROBE_{clip_idx}", {}).get("result")
                if not probe_clip:
                    try:
                        probe = AudioProbe(config["settings"])
                        probe_clip = probe.analyze(clip_path)
                        state_mgr.update_stage(f"AUDIO_PROBE_{clip_idx}", "DONE", probe_clip)
                    except Exception as e:
                        logger.warning(f"Audio probe fallback (clip {clip_idx}): {e}")
                        probe_clip = {'audio_spatial': False, 'dominant_side': 'none', 'confidence': 0.0}
                        state_mgr.update_stage(f"AUDIO_PROBE_{clip_idx}", "DONE", probe_clip)
                
                # 5. Decision
                framing_clip = state["stages"].get(f"DECISION_{clip_idx}", {}).get("result")
                if not framing_clip:
                    override_mode = config.get("output", {}).get("framing_mode", "auto")
                    
                    if override_mode != "auto":
                         framing_clip = override_mode
                         state_mgr.update_stage(f"DECISION_{clip_idx}", "DONE", framing_clip)
                         logger.info(f"🧠 Framing OVERRIDE used: {framing_clip}")
                    else:
                        try:
                            engine = DecisionEngine(config)
                            framing_clip = engine.decide(probe_clip)
                            state_mgr.update_stage(f"DECISION_{clip_idx}", "DONE", framing_clip)
                            logger.info(f"🧠 Decision (clip {clip_idx}): {framing_clip}")
                        except Exception as e:
                            logger.warning(f"Decision fallback (clip {clip_idx}): {e}")
                            framing_clip = config["settings"].get("fallback", {}).get("default_mode", "FIT_BLUR")
                            state_mgr.update_stage(f"DECISION_{clip_idx}", "DONE", framing_clip)
                
                # 6. Render
                if state["stages"].get(f"RENDER_{clip_idx}", {}).get("status") != "DONE":
                    _hw_stage("RENDER")
                    try:
                        logger.info(f"🎬 Rendering (clip {clip_idx})...")
                        
                        # Determine skip_subs logic (User Option overrides Config)
                        config_skip = config.get("settings", {}).get("subtitle_generation", {}).get("manual_override", False)
                        user_skip = state.get("options", {}).get("skip_subs", False)
                        final_skip_subs = user_skip or config_skip
                        
                        if user_skip:
                             logger.info("🚫 User requested to SKIP subtitles for this job.")
                        
                        render(clip_path, output_clip, subs_clip, framing_clip, logger=logger, skip_subs=final_skip_subs)
                        state_mgr.update_stage(f"RENDER_{clip_idx}", "DONE", str(output_clip))
                        logger.info(f"✅ Clip {clip_idx} complete: {output_clip.name}")
                    except Exception as e:
                        logger.error(f"Render failed (clip {clip_idx}): {e}")
                        continue

                # 7. Hook Validate (Required)
                hook_stage = state["stages"].get(f"HOOK_VALIDATE_{clip_idx}", {})
                if hook_stage.get("status") != "DONE":
                    try:
                        check_cancel(job_dir)
                        from modules.hook_validator import resolve_required_hook

                        state_now = state_mgr.load()
                        subtitle_meta = (
                            ((state_now.get("stages") or {}).get(f"SUBTITLE_{clip_idx}", {}) or {})
                            .get("result", {})
                            .get("hook_overlay_meta")
                        )
                        source_title_clip = (
                            ((state_now.get("stages") or {}).get("DOWNLOAD", {}) or {})
                            .get("result", {})
                            .get("title", "")
                        )

                        hook_result = resolve_required_hook(
                            clip_data=clip_data,
                            subtitle_meta=subtitle_meta,
                            transcript_path=transcript_clip,
                            config=config,
                            source_title=str(source_title_clip or ""),
                        )

                        if not hook_result.get("ok"):
                            state_mgr.update_stage(f"HOOK_VALIDATE_{clip_idx}", "FAILED", {
                                "error": hook_result.get("error") or "HOOK_REQUIRED_NOT_RESOLVED",
                                "source": hook_result.get("source") or "none",
                                "word_count": int(hook_result.get("word_count") or 0),
                                "attempts": int(hook_result.get("attempts") or 0),
                                "grade": hook_result.get("grade") if isinstance(hook_result.get("grade"), dict) else {},
                            })
                            logger.error(f"❌ Hook required failed (clip {clip_idx}): {hook_result.get('error')}")
                            continue

                        state_mgr.update_stage(f"HOOK_VALIDATE_{clip_idx}", "DONE", {
                            "hook_text": str(hook_result.get("hook_text") or ""),
                            "source": str(hook_result.get("source") or "none"),
                            "word_count": int(hook_result.get("word_count") or 0),
                            "attempts": int(hook_result.get("attempts") or 0),
                            "grade": hook_result.get("grade") if isinstance(hook_result.get("grade"), dict) else {},
                        })
                    except JobCancelledException:
                        raise
                    except Exception as e:
                        state_mgr.update_stage(f"HOOK_VALIDATE_{clip_idx}", "FAILED", {"error": str(e)})
                        logger.error(f"Hook validate failed (clip {clip_idx}): {e}")
                        continue

                # 8. Intro Compose (Required)
                intro_stage = state["stages"].get(f"INTRO_{clip_idx}", {})
                if intro_stage.get("status") != "DONE":
                    _hw_stage("INTRO")
                    try:
                        check_cancel(job_dir)
                        from modules.clip_intro import build_required_intro

                        state_now = state_mgr.load()
                        hook_meta = ((state_now.get("stages") or {}).get(f"HOOK_VALIDATE_{clip_idx}", {}) or {}).get("result", {})
                        hook_text = str(hook_meta.get("hook_text") or "").strip()
                        if not hook_text:
                            raise RuntimeError("HOOK_REQUIRED_EMPTY")

                        intro_output = job_dir / f"output_vertical_{clip_idx}_intro.mp4"
                        intro_result = build_required_intro(
                            input_video=output_clip,
                            output_video=intro_output,
                            hook_text=hook_text,
                            config=config,
                            logger=logger,
                        )
                        state_mgr.update_stage(f"INTRO_{clip_idx}", "DONE", intro_result)
                        logger.info(f"✅ Intro required complete (clip {clip_idx}): {intro_output.name}")
                    except JobCancelledException:
                        raise
                    except Exception as e:
                        state_mgr.update_stage(f"INTRO_{clip_idx}", "FAILED", {"error": str(e)})
                        logger.error(f"Intro required failed (clip {clip_idx}): {e}")
                        continue

                try:
                    state_now = state_mgr.load()
                    ready_now, _ready_blocked = _filter_clips_by_hook_intro_stage(
                        state_now,
                        [{
                            "clip_idx": clip_idx,
                            "moment": clip_data.get("moment", {}),
                        }],
                        config,
                    )
                    if ready_now:
                        try:
                            from modules.upload_quality_gate import gate_clip_list

                            ready_now, _ = gate_clip_list(job_dir, ready_now, config=config)
                        except Exception:
                            pass

                    if ready_now and not any(int(c.get("clip_idx")) == int(clip_idx) for c in ready_upload_clips):
                        ready_upload_clips.extend(ready_now)
                        if _should_stop_multiclip_processing(len(ready_upload_clips), upload_budget):
                            logger.info(
                                "🎯 Ready upload target reached early; "
                                f"stopping additional clip processing at {len(ready_upload_clips)} ready clip(s)."
                            )
                            break
                except Exception as e:
                    logger.warning(f"Ready-clip budget check failed (clip {clip_idx}): {e}")
            
            # All clips processed
            logger.info(f"\n{'='*60}")
            logger.info(f"✨ All {len(extracted_clips)} clips processed!")
            logger.info(f"{'='*60}")
            
            # === APPROVAL CHECK ===
            # REFRESH STATE to ensure we see the RENDER results
            state = state_mgr.load()

            # === COLLECT RENDERED CLIPS ===
            rendered_clips = []
            hook_intro_blocked = []
            for clip_data in extracted_clips:
                clip_idx = clip_data['clip_idx']
                hook_status = state["stages"].get(f"HOOK_VALIDATE_{clip_idx}", {}).get("status")
                intro_stage = state["stages"].get(f"INTRO_{clip_idx}", {})
                intro_status = intro_stage.get("status")
                intro_result = (intro_stage.get("result") or {}).get("output_path")

                if str(hook_status).upper() != "DONE":
                    hook_intro_blocked.append({"clip_idx": clip_idx, "reason": "HOOK_REQUIRED_NOT_DONE"})
                    continue

                if str(intro_status).upper() != "DONE":
                    hook_intro_blocked.append({"clip_idx": clip_idx, "reason": "INTRO_REQUIRED_NOT_DONE"})
                    continue

                if intro_result and Path(intro_result).exists():
                    rendered_clips.append({
                        "clip_idx": clip_idx,
                        "path": intro_result,
                        "moment": clip_data.get("moment", {})
                    })
                else:
                    hook_intro_blocked.append({"clip_idx": clip_idx, "reason": "INTRO_OUTPUT_MISSING"})

            # Strict pre-approval quality gate: avoid wasting human approval on clips
            gated_out = []
            try:
                from modules.upload_quality_gate import gate_clip_list
                rendered_clips, gated_out = gate_clip_list(job_dir, rendered_clips, config=config)
                if gated_out:
                    logger.info(f"⛔ Pre-approval gate blocked {len(gated_out)} clip(s): {gated_out[:3]}")
            except Exception:
                gated_out = []

            if not rendered_clips and (gated_out or hook_intro_blocked):
                # Nothing left to approve/upload after strict gate
                state_mgr.update_stage("APPROVAL", "GATED_OUT", {
                    "clips": [],
                    "gated_out": gated_out,
                    "hook_intro_blocked": hook_intro_blocked,
                    "timestamp": time.time(),
                })
                state_mgr.update_stage("UPLOAD", "SKIPPED", {
                    "uploaded_count": 0,
                    "videos": [],
                    "timestamp": time.time(),
                    "reason": "All rendered clips failed required hook+intro and/or strict pre-approval quality gate",
                    "blocked": gated_out,
                    "hook_intro_blocked": hook_intro_blocked,
                })
                _set_job_status_safe("DONE")
                return True

            # === APPROVAL CONFIG ===
            # Handle nested config structure (settings.framing.require_approval) or root-level framing
            logger.info(f"🔍 DEBUG CONFIG: Framing={config.get('settings', {}).get('framing', {})}")
            logger.info(f"🔍 DEBUG CONFIG: RootFraming={config.get('framing', {})}")
            require_approval = config.get("settings", {}).get("framing", {}).get("require_approval", False)
            if not require_approval:
                 require_approval = config.get("framing", {}).get("require_approval", False)

            # === TELEGRAM APPROVAL (Multi-Clip) ===
            telegram_config = config.get('telegram', {})
            approval_status = state["stages"].get("APPROVAL", {}).get("status")
            
            logger.info(f"DEBUG TELEGRAM: Enabled={telegram_config.get('enabled')}, Clips={len(rendered_clips)}, Status={approval_status}")
            
            if require_approval and telegram_config.get('enabled', False) and rendered_clips and approval_status != "APPROVED":
                try:
                    logger.info("📱 Telegram Approval (Distributed Mode) Processing...")
                    
                    # 1. Initialize Local Bot (Sender Only)
                    bot_token = str(telegram_config.get('bot_token', '')).strip()
                    chat_id = str(telegram_config.get('chat_id', '')).strip()
                    
                    if not bot_token or ":" not in bot_token:
                        logger.error("❌ Invalid Telegram Token. Skipping approval.")
                        approved_clips = rendered_clips
                    else:
                        local_bot = TelegramApprovalBot(bot_token, chat_id)
                        
                        # 2. Cleanup Old Decision Files
                        working_dir = Path(job_dir)
                        for f in working_dir.glob("clip_*_decision.json"):
                            try:
                                f.unlink()
                            except: pass

                        # 3. Batch Send
                        pending_clips = [] # List of clip dicts
                        approved_clips = [] # Initialize BEFORE send loop (Fix UnboundLocalError)
                        logger.info(f"📤 Sending {len(rendered_clips)} clips via Telegram Worker...")
                        
                        for i, clip in enumerate(rendered_clips):
                            # Include niche in caption if specified
                            niche_info = f" | Niche: {niche}" if niche != "auto" else ""
                            caption = f"Job {job_id} - Clip {clip['clip_idx']} ({i+1}/{len(rendered_clips)}){niche_info}\n{url}"
                            
                            # Use Rich Callback: approve:<job_id>:<clip_idx>
                            msg = local_bot.send_video_for_approval(
                                clip['path'], 
                                caption, 
                                job_id=job_id, 
                                clip_idx=clip['clip_idx']
                            )
                            
                            if msg:
                                pending_clips.append(clip)
                                logger.info(f"   Sent Clip {clip['clip_idx']} (Msg {msg.message_id}). Waiting for worker response...")
                            else:
                                logger.error(f"❌ Failed to send Clip {clip['clip_idx']}. Auto-Keeping.")
                                approved_clips.append(clip) # Fallback
                            
                            time.sleep(2) # Rate limit

                        # 4. Batch Wait (File Polling)
                        logger.info(f"⏳ Polling 'clip_*_decision.json' files for {len(pending_clips)} clips...")
                        
                        start_wait = time.time()
                        TIMEOUT = 3600 # 1 Hour
                        
                        while pending_clips and (time.time() - start_wait < TIMEOUT):
                            remaining = []
                            for clip in pending_clips:
                                decision_file = job_dir / f"clip_{clip['clip_idx']}_decision.json"
                                
                                if decision_file.exists():
                                    try:
                                        with open(decision_file, 'r') as f:
                                            data = json.load(f)
                                        
                                        action = data.get('action')
                                        user = data.get('user')
                                        
                                        if action == 'approve':
                                            logger.info(f"✅ Clip {clip['clip_idx']} APPROVED by {user}.")
                                            approved_clips.append(clip)
                                        else:
                                            logger.info(f"❌ Clip {clip['clip_idx']} REJECTED by {user}. Deleting.")
                                            safe_delete(Path(clip['path']), job_dir)
                                            
                                        # Cleanup file
                                        try: decision_file.unlink() 
                                        except: pass
                                        
                                    except Exception as e:
                                        logger.error(f"Error reading decision for Clip {clip['clip_idx']}: {e}")
                                        # Keep waiting? Or assume fail? Let's keep waiting.
                                        remaining.append(clip)
                                else:
                                    remaining.append(clip)
                            
                            pending_clips = remaining
                            if pending_clips:
                                time.sleep(2) # Poll interval
                        
                        if pending_clips:
                            logger.warning(f"⚠️ Timeout waiting for: {[c['clip_idx'] for c in pending_clips]}")
                            # Auto-approve or Reject remaining? 
                            # Let's keep them to be safe.
                            approved_clips.extend(pending_clips)

                    # 5. Finalize
                    if not approved_clips:
                         logger.warning("❌ All clips rejected by user.")
                         state_mgr.update_stage("APPROVAL", "REJECTED_ALL")
                         _set_job_status_safe("REJECTED")
                         return False

                    logger.info(f"✨ Approval Process Complete. {len(approved_clips)} approved.")
                    rendered_clips = approved_clips 
                    
                    state_mgr.update_stage("APPROVAL", "APPROVED")
                    state_mgr.update_stage("TELEGRAM_APPROVAL", "APPROVED")
                    
                except Exception as e:
                    logger.error(f"Telegram Approval Logic Failed: {e}")
                    import traceback
                    traceback.print_exc()
                    # Fallback: Do not block pipeline on bot error
                    logger.info("⚠️ Proceeding despite Telegram failure (Fallback).")

                    state_mgr.update_stage("APPROVAL", "TELEGRAM_ERROR", {"error": str(e)})
                    _set_job_status_safe("FAILED")
                    return False # Strict Fail

            # === APPROVAL CHECK ===
            approval_status = state["stages"].get("APPROVAL", {}).get("status")

            if require_approval and approval_status != "APPROVED":
                if rendered_clips:
                    logger.info(f"⏸️  Job requires approval before upload ({len(rendered_clips)} clips)")
                    state_mgr.update_stage("APPROVAL", "WAITING", {
                        "clips": rendered_clips,
                        "gated_out": gated_out,
                        "timestamp": time.time()
                    })
                    _set_job_status_safe("WAITING_APPROVAL")
                    return "WAITING_APPROVAL"
            
            # === UPLOAD STAGE (only if not requiring approval) ===
            # === UPLOAD STAGE ===
            if config.get("youtube", {}).get("enabled", False) and rendered_clips:
                _hw_stage("UPLOAD")
                
                # Check for existing approval
                current_approval = state["stages"].get("APPROVAL", {}).get("status")
                
                if current_approval == "APPROVED":
                     logger.info("🚀 Starting YouTube upload (MANUAL APPROVED mode)")
                     # Pass just the clips that were approved? Or all rendered? 
                     # Typically rendered_clips matches what was approved.
                     upload_approved_clips(job_id, config)
                
                elif not require_approval:
                    logger.info("🚀 Starting YouTube upload (AUTO mode)")
                    # Auto-approve for the upload function to work
                    state_mgr.update_stage("APPROVAL", "APPROVED", {
                        "auto_approved": True, 
                        "clips": rendered_clips,
                        "approved_at": time.time()
                    })
                    # Call the reusable upload function directly
                    upload_approved_clips(job_id, config)

            elif rendered_clips:
                logger.info("📦 YouTube upload disabled, queueing clips for scheduled upload")
                if not require_approval:
                    state_mgr.update_stage("APPROVAL", "APPROVED", {
                        "auto_approved": True,
                        "clips": rendered_clips,
                        "approved_at": time.time()
                    })
                queued = _enqueue_pending_uploads(
                    job_id,
                    rendered_clips,
                    config,
                    reason="youtube_disabled",
                    source_title=source_title,
                )
                state_mgr.update_stage("UPLOAD", "QUEUED", {
                    "uploaded_count": 0,
                    "queued_count": len(queued),
                    "queued": queued,
                    "videos": [],
                    "timestamp": time.time(),
                    "reason": "YouTube uploads disabled in config",
                })

            # CLEANUP
            # CLEANUP
            if config.get("output", {}).get("cleanup_enabled", False):
                logger.info("🧹 performing cleanup (Safe Mode)...")
                try:
                    # Delete intermediate clip files
                    for item in job_dir.glob("audio_*.wav"): safe_delete(item, job_dir)
                    for item in job_dir.glob("transcript_*.json"): safe_delete(item, job_dir)
                    for item in job_dir.glob("subs_*.ass"): safe_delete(item, job_dir)
                    
                    # Safe delete source video
                    if video_path and video_path.exists():
                        if safe_delete(video_path, job_dir):
                            logger.info(f"   Deleted source video: {video_path.name}")
                        else:
                            logger.warning(f"   Skipped deletion of external source video: {video_path}")
                except Exception as e:
                    logger.warning(f"Cleanup error: {e}")

            _write_readiness_summary_safe()

            _set_job_status_safe("DONE")
            return True  # Skip single-clip pipeline below
        
        # Old AI Clipping block removed/superseded
        # [REMOVED OLD BLOCK]

        # [REMOVED TEST TRIM BLOCK]
        
        # --- 2. Audio Spatial Probe (v1.1) ---
        probe_result = state["stages"].get("AUDIO_PROBE", {}).get("result")
        if not probe_result or state["stages"].get("AUDIO_PROBE", {}).get("status") != "DONE":
            try:
                probe = AudioProbe(config["settings"]) # Pass settings dict
                probe_result = probe.analyze(video_path)
                state_mgr.update_stage("AUDIO_PROBE", "DONE", probe_result)
            except Exception as e:
                logger.error(f"Audio Probe failed: {e}")
                # Fallback: assume mono
                probe_result = {'audio_spatial': False, 'dominant_side': 'none', 'confidence': 0.0}
                state_mgr.update_stage("AUDIO_PROBE", "DONE", probe_result) # Don't block pipeline
        else:
            logger.info("⏭️ Audio Probe skipped (Done)")

        # --- 3. Framing Analysis (Legacy YuNet - Optional/Fallback Input) ---
        # Might be needed if Decision Strategy uses ASD or Face Count fallback.
        # For now, we run it to log data, but v1.1 Decision Engine primarily uses Audio currently.
        framing_data = state["stages"].get("FRAMING_ANALYSIS", {}).get("result")
        if not framing_data or state["stages"].get("FRAMING_ANALYSIS", {}).get("status") != "DONE":
            try:
                model_path = Path(config["paths"]["models_dir"]) / "face_detection_yunet_2023mar.onnx"
                # Only run if model exists
                if model_path.exists():
                    analyzer = FramingAnalyzer(model_path)
                    framing_data = analyzer.analyze(video_path, sampling_rate=0.5) # Lower sample rate for aux data
                else:
                    framing_data = "UNKNOWN"
                state_mgr.update_stage("FRAMING_ANALYSIS", "DONE", framing_data)
            except Exception as e:
                logger.warning(f"Framing Analysis warning: {e}")
                state_mgr.update_stage("FRAMING_ANALYSIS", "DONE", "FAILED") # Non-blocking
                framing_data = "FAILED"
        else:
            logger.info("⏭️ Framing Analysis skipped (Done)")

        # --- 4. Decision Engine (v1.1) ---
        framing_mode = state["stages"].get("DECISION", {}).get("result")
        
        # Check for config override (Fix for Bug #1: Framing Mode Ignored)
        override_mode = config.get("output", {}).get("framing_mode", "auto")
        
        if not framing_mode or state["stages"].get("DECISION", {}).get("status") != "DONE":
            # If override is active, skip AI decision
            if override_mode != "auto":
                 framing_mode = override_mode
                 state_mgr.update_stage("DECISION", "DONE", framing_mode)
                 logger.info(f"🧠 Framing OVERRIDE used: {framing_mode}")
            else:
                try:
                    engine = DecisionEngine(config)
                    # Future: Pass framing_data (face info) to decide() if needed
                    framing_mode = engine.decide(probe_result) 
                    state_mgr.update_stage("DECISION", "DONE", framing_mode)
                    logger.info(f"🧠 Decision: {framing_mode}")
                except Exception as e:
                    logger.error(f"Decision failed: {e}")
                    # Fallback
                    framing_mode = config["settings"].get("fallback", {}).get("default_mode", "FIT_BLUR")
                    state_mgr.update_stage("DECISION", "DONE", framing_mode)

        if status_callback: status_callback("Extracting Audio...", 20)
        # --- Stage 2: Audio Extraction ---
        if state_mgr.load()["stages"].get("AUDIO_EXTRACT", {}).get("status") != "DONE":
            try:
                audio_path = job_dir / "audio.wav"
                extract_audio(video_path, audio_path)
                state_mgr.update_stage("AUDIO_EXTRACT", "DONE")
            except Exception as e:
                logger.error(f"Audio extract failed: {e}")
                state_mgr.update_stage("AUDIO_EXTRACT", "FAILED", str(e))
                return False
        else:
            logger.info("⏭️ Audio Extract skipped (Done)")

        if status_callback: status_callback("Transcribing Audio...", 30)
        # --- Stage 3: Transcription ---
        transcript_json = job_dir / "transcript.json"
        if state_mgr.load()["stages"].get("TRANSCRIBE", {}).get("status") != "DONE":
            try:
                # Use subprocess to isolate CTranslate2/Whisper crash on Windows
                logger.info(f"🎙️ Transcribing (subprocess): {audio_path.name}")
                
                cmd = [
                    sys.executable, 
                    str(Path(__file__).parent / "modules" / "legacy" / "transcriber.py"),
                    str(audio_path),
                    "--model", config["settings"]["whisper_model"],
                    "--output", str(transcript_json)
                ]
                
                env = os.environ.copy()
                env["PYTHONIOENCODING"] = "utf-8"
                
                # Check for crash but success (the specific Windows bug)
                result = subprocess.run(cmd, capture_output=True, text=True, env=env, encoding='utf-8')
                
                # Log output for debugging
                if result.stdout: logger.info(f"Transcriber Output: {result.stdout[:200]}...")
                if result.stderr: logger.warning(f"Transcriber Stderr: {result.stderr[:200]}...")

                if transcript_json.exists() and transcript_json.stat().st_size > 0:
                     logger.info("✅ Transcription subprocess success (File created)")
                     state_mgr.update_stage("TRANSCRIBE", "DONE")
                else:
                     raise Exception(f"Transcription failed (No output). Exit: {result.returncode}, Err: {result.stderr}")

            except Exception as e:
                logger.error(f"Transcription failed: {e}")
                state_mgr.update_stage("TRANSCRIBE", "FAILED", str(e))
                return False
        else:
            logger.info("⏭️ Transcription skipped (Done)")

        # --- 7. Subtitle Gen ---
        ass_path = job_dir / "subs.ass"
        # --- 7. Subtitle Gen ---
        ass_path = job_dir / "subs.ass"
        if state["stages"].get("SUBTITLE", {}).get("status") != "DONE":
            try:
                sub_gen = SubtitleGenerator(config)
                success = sub_gen.generate(transcript_json, ass_path)
                if success:
                    state_mgr.update_stage("SUBTITLE", "DONE")
                else:
                     raise Exception("Subtitle generation returned False")
            except Exception as e:
                logger.error(f"Subtitle gen failed: {e}")
                state_mgr.update_stage("SUBTITLE", "FAILED", str(e))
                return False
        else:
            logger.info("⏭️ Subtitles skipped (Done)")

        # --- 8. Render ---
        output_video = job_dir / "output_vertical.mp4"
        if state["stages"].get("RENDER", {}).get("status") != "DONE":
            try:
                # Pass framing_mode from Decision Engine
                render(video_path, output_video, ass_path, framing_mode, logger=logger)
                state_mgr.update_stage("RENDER", "DONE", str(output_video))
            except Exception as e:
                logger.error(f"Render failed: {e}")
                state_mgr.update_stage("RENDER", "FAILED", str(e))
                return False
        else:
            logger.info("⏭️ Render skipped (Done)")

        # --- 9. Telegram Approval (IPC Mode) ---
        telegram_config = config.get('telegram', {})
        if telegram_config.get('enabled', False):
            logger.info("📱 Telegram Approval Enabled (IPC Mode)")
            
            # Check if already approved
            approval_status = state["stages"].get("TELEGRAM_APPROVAL", {}).get("status")
            
            if approval_status != "APPROVED":
                try:
                    bot_token = telegram_config.get('bot_token')
                    chat_id = telegram_config.get('chat_id')
                    
                    if not bot_token or not chat_id:
                        logger.warning("⚠️ Telegram enabled but token/chat_id missing. Skipping.")
                    else:
                        bot_token = str(bot_token).strip()
                        chat_id = str(chat_id).strip()
                        
                        logger.info(f"🔑 Telegram Token (Masked): {bot_token[:5]}...{bot_token[-5:]}")
                        
                        bot = TelegramApprovalBot(bot_token, chat_id)
                        
                        # Use output_video (Defined in Render Block)
                        # Fallback if variable missing in scope (Unlikely)
                        target_video = output_video if 'output_video' in locals() else (job_dir / "output_vertical.mp4")
                        
                        # Determine Index (Default to 1)
                        current_idx = clip_idx if 'clip_idx' in locals() else 1
                        
                        # Send Video
                        logger.info(f"📤 Sending video to Telegram (Clip {current_idx})...")
                        niche_info = f" | Niche: {niche}" if niche != "auto" else ""
                        msg = bot.send_video_for_approval(
                            str(target_video), 
                            caption=f"Job {job_id} [{current_idx}]{niche_info}\n{url}",
                            job_id=job_id,
                            clip_idx=current_idx
                        )
                        
                        if msg:
                            state_mgr.update_stage("TELEGRAM_APPROVAL", "WAITING", {"message_id": msg.message_id})
                            
                            # Wait for IPC Decision
                            logger.info("⏳ Waiting for user approval on Telegram (IPC)...")
                            approved = bot.wait_for_approval(
                                msg.message_id, 
                                job_dir=job_dir,
                                clip_idx=current_idx,
                                timeout_seconds=3600
                            )
                            
                            if approved:
                                logger.info("✅ Jobs APPROVED via Telegram!")
                                state_mgr.update_stage("TELEGRAM_APPROVAL", "APPROVED")
                            elif approved is False:
                                logger.info("❌ Job REJECTED via Telegram.")
                                state_mgr.update_stage("TELEGRAM_APPROVAL", "REJECTED")
                                _set_job_status_safe("REJECTED")
                                return False # Stop processing
                            else:
                                logger.error("⚠️ Telegram approval timed out.")
                                state_mgr.update_stage("TELEGRAM_APPROVAL", "TIMEOUT")
                                _set_job_status_safe("TIMEOUT")
                                return False 
                        else:
                             logger.error("❌ Failed to send Telegram video (Message Object Null).")
                except Exception as e:
                     logger.error(f"Telegram Approval CRITICAL ERROR: {e}")
                     # Do not crash the job, just skip approval
            else:
                 logger.info("⏭️ Telegram Approval skipped (Already Approved)")

        logger.info(f"✨ Job {job_id} Completed! Output: {output_video}")
        _write_readiness_summary_safe()
        _set_job_status_safe("DONE")
        return True
    
        return True
    
    except JobCancelledException:
        logger.warning(f"🛑 Job {job_id} CANCELLED by user.")
        state_mgr.update_stage("CANCELLED", "CANCELLED")
        _write_readiness_summary_safe()
        _set_job_status_safe("CANCELLED")
        
        # Cleanup
        logger.info("Cleaning up interim files...")
        cleanup_interim_files(job_dir)
        
        return False

    except Exception as e:
        # ===== GLOBAL EXCEPTION HANDLER =====
        # Catches ANY unhandled exception in the entire pipeline
        error_msg = f"🔴 CATASTROPHIC FAILURE in job {job_id}: {str(e)}"
        logger.error(error_msg)
        logger.error(f"Exception type: {type(e).__name__}")
        
        # Try to update state (best effort)
        try:
            state_mgr.update_stage("GLOBAL_ERROR", "FAILED", error_msg)
            _set_job_status_safe("FAILED")
            _write_readiness_summary_safe()
        except:
            pass  # If even state update fails, log to file
        
        # Log to file as final resort
        try:
            with open(job_dir / "CRITICAL_ERROR.txt", "w") as f:
                f.write(f"Job: {job_id}\n")
                f.write(f"URL: {url}\n")
                f.write(f"Error: {error_msg}\n")
                f.write(f"Type: {type(e).__name__}\n")
        except:
            pass
        
        return False
    
    finally:
        # ===== CLEANUP BLOCK (ALWAYS RUNS) =====
        # This ensures cleanup even if exception occurred or function returned early
        try:
            if hw_monitor:
                try:
                    final_status = str((state_mgr.load() or {}).get("status") or "UNKNOWN")
                except Exception:
                    final_status = "UNKNOWN"
                hw_monitor.stop(final_status=final_status)
        except Exception as e:
            logger.warning(f"[HW_MON] stop failed (fail-open): {e}")
        logger.info(f"🧹 Cleanup: Job {job_id} finished (success or failure)")
        # Future: Add resource cleanup here (close files, release locks, etc.)

def main():
    # 1. Parse Arguments (Hybrid Mode: CLI or Daemon)
    parser = argparse.ArgumentParser(description="BMAD Runner")
    parser.add_argument("--youtube_url", help="YouTube URL to process")
    parser.add_argument("--job_id", help="Explicit Job ID")
    parser.add_argument("--config", help="JSON Config String (Overrides)")
    parser.add_argument("--log_file", help="Custom Log File Path")
    parser.add_argument("--output_dir", help="Custom Output Directory")
    parser.add_argument("--mode", choices=["smart", "legacy"], default=None,
                        help="Processing mode: 'smart' (VAD + sampling) or 'legacy' (full transcription). Default from config.")
    parser.add_argument("--niche", choices=["podcast", "comedy", "educational", "motivational", "storytelling", "tutorial", "default", "auto"], default="auto",
                        help="Content niche for Indonesian-optimized viral detection. 'auto' detects genre automatically.")
    
    args, unknown = parser.parse_known_args()

    # Load Base Config
    # Load Base Config
    try:
        config = load_config()
        print(f"🔍 DEBUG: Loaded Config Telegram: {config.get('telegram')}")
    except Exception as e:
        print(f"Config Error: {e}")
        return

    # === MODE A: SINGLE JOB (CLI) ===
    if args.youtube_url and args.job_id:
        print(f"🚀 Starting Single Job Mode: {args.job_id}")
        
        # Merge Runtime Config
        if args.config:
            try:
                runtime_opts = json.loads(args.config)
                # print(f"DEBUG: Merging Config: {runtime_opts}")
                config = ConfigMerger.merge(config, runtime_opts)
            except Exception as e:
                print(f"❌ Config Merge Failed: {e}")
                return
        
        # Override mode if specified via CLI
        if args.mode:
            if "settings" not in config:
                config["settings"] = {}
            if "smart_mode" not in config["settings"]:
                config["settings"]["smart_mode"] = {}
            config["settings"]["smart_mode"]["default_mode"] = args.mode
            print(f"🔧 Mode Override: {args.mode}")

        # Override Output Dir if provided
        if args.output_dir:
            config["paths"]["output_dir"] = args.output_dir

        success = run_job(
            url=args.youtube_url, 
            job_id=args.job_id, 
            config=config, 
            log_file_override=args.log_file,
            niche=args.niche
        )
        sys.exit(0 if success else 1)

    # === MODE B: DAEMON (Queue Loop) ===
    else:
        # Initialize QueueManager
        runtime_dir = Path(config["paths"]["runtime_dir"])
        manager = QueueManager(runtime_dir)
        print(f"✅ Queue Manager Initialized. Monitoring: {manager.queue_file}")
        print("Press Ctrl+C to stop.")
        last_pause_reason = None

        while True:
            try:
                config = _refresh_live_runtime_controls(config)
                try:
                    from bmad_mcp import db as mcp_db
                    pause_reason = _get_queue_pause_reason(config, mcp_db)
                except Exception:
                    pause_reason = None

                if pause_reason:
                    if pause_reason != last_pause_reason:
                        print(f"⏸️ Queue intake paused: {pause_reason}")
                        last_pause_reason = pause_reason
                    time.sleep(30)
                    continue

                if last_pause_reason:
                    print("▶️ Queue intake resumed")
                    last_pause_reason = None

                job_data = manager.pop_next_job()
                
                if not job_data:
                    # No jobs, sleep and retry
                    time.sleep(5)
                    continue
                    
                url, options = job_data
                
                # Generate Job ID
                # Fix Bug #28: Daemon Job ID Collision
                # Fix Bug #51: Random Import moved to top
                job_id = options.get("mcp_job_id") or f"job_{int(time.time())}_{random.randint(1000, 9999)}"
                print(f"\n--- 🚀 Processing {job_id} ---")
                print(f"URL: {url}")
                
                # Merge options into config settings
                # Use the new Merger class here too for consistency!
                # But QueueManager returns raw dict options, so we can use Merger directly.
                job_config = ConfigMerger.merge(config, options)
                # Fix Bug #50: Daemon Mode Config Validation
                ConfigValidator.validate(job_config)
                
                if "provider" in options:
                    print(f"🔧 Override: Provider = {options['provider']}")

                if "youtube_profile" in options:
                    print(f"🔧 Override: YouTube Profile = {options['youtube_profile']}")
                    
                # Run Job
                niche = options.get("niche", "auto")
                success = run_job(url, job_id, job_config, niche=niche)
                
                # Archive
                if success == "WAITING_APPROVAL":
                    status = "WAITING_APPROVAL"
                else:
                    status = "COMPLETED" if success else "FAILED"
                manager.archive_job(url, options, status, job_id)
                print(f"--- 🏁 Job {status} ---\n")
                
            except KeyboardInterrupt:
                print("\nStopping Worker...")
                break
            except Exception as e:
                print(f"Worker Loop Error: {e}")
                time.sleep(5)

if __name__ == "__main__":
    main()
