"""
BMAD CLI Wrapper
Alternative entrypoint for OpenClaw (via shell execution) bridging to the MCP Tools.
Usage: python bmad_cli.py <command> [args...]
"""
import argparse
import sys
import json
from pathlib import Path
import yaml
import re
import urllib.request
import urllib.error
from urllib.parse import urlencode

# Ensure BMAD root is on Python path
BMAD_ROOT = Path(__file__).parent
if str(BMAD_ROOT) not in sys.path:
    sys.path.insert(0, str(BMAD_ROOT))

# Setup logging: in CLI mode we want actual function outputs to be pure JSON 
# so OpenClaw can parse them easily. We initialize the logging middleware but 
# we can let it write to file while suppressing console output if needed.
# For now, standard logging will still print to stderr, so stdout is clean JSON.
import logging
from bmad_mcp.logging_middleware import setup_mcp_logging
mcp_logger = setup_mcp_logging()
# Force console handler to only show WARNING and above on stderr so stdout stays clean JSON
for h in mcp_logger.handlers:
    if isinstance(h, logging.StreamHandler):
        h.setLevel(logging.WARNING)

# ─── Import Tools ────────────────────────────────────────────
from bmad_mcp.tools.jobs import bmad_submit_job, bmad_get_job_status, bmad_list_jobs, bmad_wait_for_job
from bmad_mcp.tools.artifacts import bmad_get_moments, bmad_get_outputs, bmad_tail_log, bmad_get_clip_text_pack
from bmad_mcp.tools.evaluation import bmad_generate_text_pack, bmad_evaluate_clarity
from bmad_mcp.tools.upload import bmad_upload_clip_to_youtube
from bmad_mcp.tools.sources import yt_list_new_uploads, bmad_register_sources
from bmad_mcp.tools.orchestration import bmad_daily_quota_run
from modules.legacy.llm_provider import get_provider
from modules.research_governance import (
    list_proposals as research_list_proposals,
    show_proposal as research_show_proposal,
    approve_proposal as research_approve_proposal,
    reject_proposal as research_reject_proposal,
    apply_proposal as research_apply_proposal,
    rollback_proposal as research_rollback_proposal,
    diff_proposal as research_diff_proposal,
    dry_run_apply as research_dry_run_apply,
    ingest_research_run as research_ingest_run,
)

# For hardening tools, we can import them from db directly or server. 
# We'll just define wrappers here to keep it simple without importing the FastMCP instance
from bmad_mcp import db
import subprocess
from bmad_mcp.config import QUEUE_FILE

def bmad_health_check():
    """Matches the logic in server.py health_check tool"""
    checks = {}
    try:
        result = subprocess.run(["tasklist", "/FI", "IMAGENAME eq python.exe", "/FO", "CSV"], capture_output=True, text=True, timeout=5)
        python_procs = result.stdout.count("python.exe")
        checks["worker_daemon"] = {"status": "OK" if python_procs > 1 else "WARNING", "python_processes": python_procs}
    except Exception as e:
        checks["worker_daemon"] = {"status": "ERROR", "error": str(e)}

    try:
        if QUEUE_FILE.exists():
            lines = QUEUE_FILE.read_text(encoding="utf-8").splitlines()
            pending = [l for l in lines if l.strip() and not l.strip().startswith("#")]
            checks["queue"] = {"status": "OK", "pending_jobs": len(pending)}
        else:
            checks["queue"] = {"status": "WARNING", "note": "queue.txt not found"}
    except Exception:
        pass

    try:
        quota = db.get_daily_quota()
        # Keep target configurable from app_config.yaml (no hardcoded forcing).
        try:
            cfg_path = BMAD_ROOT / "config" / "app_config.yaml"
            cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
            desired = (
                (cfg.get("youtube", {}) or {}).get("daily_quota_target")
                or (cfg.get("settings", {}) or {}).get("daily_quota_target")
                or 5
            )
            desired = int(desired)
            current = int(quota.get('target') or 0)
            if desired > 0 and desired != current:
                db.set_daily_quota_target(desired)
                quota = db.get_daily_quota()
        except Exception:
            pass
        budget = db.get_gemini_budget()
        checks["database"] = {"status": "OK", "daily_uploads": f"{quota['uploaded_count']}/{quota['target']}", "gemini_calls": f"{budget['calls_made']}/{budget['daily_limit']}"}
    except Exception as e:
        checks["database"] = {"status": "ERROR", "error": str(e)}

    # YouTube API health (quota/auth blockers)
    try:
        yt_quota = db.get_lock("yt_quota_exceeded")
        yt_upload_limit = db.get_lock("yt_upload_limit_exceeded")
        yt_auth = db.get_lock("yt_auth_error")
        if yt_auth:
            checks["youtube_upload"] = {
                "status": "ERROR",
                "reason": "auth_error",
                "details": yt_auth.get("owner"),
                "until": yt_auth.get("expires_at"),
            }
        elif yt_upload_limit:
            checks["youtube_upload"] = {
                "status": "ERROR",
                "reason": "uploadLimitExceeded",
                "details": yt_upload_limit.get("owner"),
                "until": yt_upload_limit.get("expires_at"),
            }
        elif yt_quota:
            checks["youtube_upload"] = {
                "status": "ERROR",
                "reason": "quotaExceeded",
                "details": yt_quota.get("owner"),
                "until": yt_quota.get("expires_at"),
            }
        else:
            checks["youtube_upload"] = {"status": "OK"}
    except Exception as e:
        checks["youtube_upload"] = {"status": "WARNING", "error": str(e)}

    return {"checks": checks}


def _extract_youtube_url_from_info_json(info_path: Path) -> str:
    """Extract source URL from a yt-dlp style info.json without full JSON parse."""
    try:
        raw = info_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""

    m = re.search(r'"webpage_url"\s*:\s*"([^"]+)"', raw)
    if m:
        return m.group(1)

    m = re.search(r'"original_url"\s*:\s*"([^"]+)"', raw)
    if m:
        return m.group(1)

    m = re.search(r'"id"\s*:\s*"([A-Za-z0-9_-]{11})"', raw)
    if m:
        return f"https://www.youtube.com/watch?v={m.group(1)}"

    return ""


def _load_allowed_channel_ids() -> list[str]:
    """Load source allowlist channel IDs from app config."""
    try:
        cfg_path = BMAD_ROOT / "config" / "app_config.yaml"
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        ids = (((cfg.get("settings") or {}).get("source") or {}).get("allowed_channel_ids") or [])
        out = [str(x).strip() for x in ids if str(x).strip()]
        return out
    except Exception:
        return []


def _api_json(base_url: str, path: str, method: str = "GET", payload: dict | None = None, timeout: int = 20) -> dict:
    """Call BMAD UI API and parse JSON response.

    Designed to be shell-quoting-safe by keeping JSON encoding inside Python.
    """
    base = (base_url or "http://127.0.0.1:5000").rstrip("/")
    url = base + path

    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, method=method.upper(), headers=headers)

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return json.loads(raw)
            except Exception:
                return {"error": "non_json_response", "status": getattr(resp, "status", None), "raw": raw[:2000]}
    except urllib.error.HTTPError as e:
        try:
            raw = e.read().decode("utf-8", errors="replace")
        except Exception:
            raw = str(e)
        try:
            body = json.loads(raw)
        except Exception:
            body = {"error": "http_error", "status": int(getattr(e, "code", 0) or 0), "raw": raw[:2000]}
        # Preserve status if not already present
        if isinstance(body, dict) and "status" not in body:
            body["status"] = int(getattr(e, "code", 0) or 0)
        return body
    except Exception as e:
        return {"error": "request_failed", "detail": str(e), "url": url}


def _normalize_signal_list(raw) -> list[str]:
    if raw is None:
        return []
    out = []
    if isinstance(raw, list):
        for x in raw:
            s = str(x).strip()
            if s:
                out.append(s)
    elif isinstance(raw, dict):
        for k, v in raw.items():
            keep = False
            if isinstance(v, (int, float)):
                keep = float(v) > 0.0
            else:
                keep = bool(v)
            if keep:
                s = str(k).strip()
                if s:
                    out.append(s)
    else:
        s = str(raw).strip()
        if s:
            out.append(s)

    dedup = []
    seen = set()
    for s in out:
        if s in seen:
            continue
        seen.add(s)
        dedup.append(s)
    return dedup


def _sync_pending_for_openclaw(payload: dict) -> dict:
    """Enrich pending-clips API payload for OpenClaw display/recommendation.

    Contract decision:
    - Display-first enrichment only (no hard filtering, no auto-approval side effects).
    - Keep original `clips` order untouched.
    - Add `openclaw_recommended_order` as a soft ranking hint.
    """
    if not isinstance(payload, dict):
        return payload
    clips = payload.get("clips")
    if not isinstance(clips, list):
        return payload

    verdict_weight = {
        "strong": 3.0,
        "moderate": 2.0,
        "weak": 1.0,
        "reject": 0.0,
        "llm_score_unavailable": 0.6,
        "skipped_low_rank": 0.5,
    }

    view = []
    ranked = []

    for c in clips:
        if not isinstance(c, dict):
            continue

        idx = c.get("clip_idx")
        verdict = str(c.get("llm_verdict") or "").strip().lower()
        hook_score = c.get("llm_hook_score")
        title = c.get("candidate_title")
        signals = _normalize_signal_list(c.get("llm_signals", []))
        c["llm_signals"] = signals

        score = verdict_weight.get(verdict, 1.0)
        try:
            if hook_score is not None:
                score += max(0.0, min(1.2, float(hook_score) / 10.0))
        except Exception:
            pass
        if title:
            score += 0.2
        gate = c.get("upload_gate")
        if isinstance(gate, dict) and gate.get("ok") is True:
            score += 0.2

        ranked.append({"clip_idx": idx, "score": round(float(score), 3)})
        view.append({
            "clip_idx": idx,
            "candidate_title": title,
            "llm_verdict": c.get("llm_verdict"),
            "llm_hook_score": hook_score,
            "llm_signals": signals,
            "niche": c.get("niche"),
            "hook_source_candidate": c.get("hook_source_candidate"),
            "hook_overlay_meta_status": c.get("hook_overlay_meta_status"),
        })

    ranked.sort(key=lambda x: x.get("score", 0.0), reverse=True)

    payload["openclaw_contract"] = {
        "mode": "display_with_recommendation",
        "auto_filtering_applied": False,
        "recommended_order_basis": ["llm_verdict", "llm_hook_score", "candidate_title", "upload_gate.ok"],
        "llm_signals_shape": "list[str]",
    }
    payload["openclaw_view"] = view
    payload["openclaw_recommended_order"] = [x.get("clip_idx") for x in ranked if x.get("clip_idx") is not None]
    payload["openclaw_recommended_scores"] = ranked
    return payload


def bmad_rerun_job(job_id: str, niche: str = "auto", provider: str = "gemini_cli", clips_per_video: int = None):
    job_dir = BMAD_ROOT / "runtime" / "jobs" / job_id
    info_path = job_dir / "info.json"
    if not info_path.exists():
        raise FileNotFoundError(f"info.json not found for job: {job_id}")

    url = _extract_youtube_url_from_info_json(info_path)
    if not url:
        raise ValueError(f"Failed to extract source URL from {info_path}")

    return bmad_submit_job(url, niche=niche, provider=provider, clips_per_video=clips_per_video)


def bmad_llm_chat(model: str, prompt: str, max_tokens: int = 200):
    """Small LLM helper for OpenClaw decisions."""
    # Never crash the caller: if provider call fails, return deterministic fallback.
    provider_name = "gemini_cli"
    try:
        # Prefer configured provider if available, default gemini_cli.
        try:
            cfg = yaml.safe_load((BMAD_ROOT / "config" / "app_config.yaml").read_text(encoding="utf-8")) or {}
            provider_name = str((((cfg.get("settings") or {}).get("llm") or {}).get("provider") or provider_name)).strip() or provider_name
        except Exception:
            provider_name = "gemini_cli"

        provider = get_provider({"moment_selection": {"provider": provider_name}})
        if hasattr(provider, "generate_text"):
            # Backward compatibility if a provider implements generate_text.
            text = provider.generate_text(prompt, max_tokens=int(max_tokens))
        elif hasattr(provider, "generate_content"):
            text = provider.generate_content(prompt)
        else:
            raise AttributeError("provider_missing_generation_method")

        if isinstance(text, (dict, list)):
            text = json.dumps(text, ensure_ascii=True)
        text = str(text or "").strip()
        if not text:
            text = '{"clip_idx": 1, "reason": "empty_response_fallback"}'

        return {
            "model": model,
            "provider": provider_name,
            "text": text,
            "fallback_used": False,
        }
    except Exception as e:
        return {
            "model": model,
            "provider": provider_name,
            "text": '{"clip_idx": 1, "reason": "llm_unavailable_fallback"}',
            "fallback_used": True,
            "warning": str(e)[:240],
        }

def bmad_get_gemini_budget():
    budget = db.get_gemini_budget()
    budget["remaining_calls"] = budget["daily_limit"] - budget["calls_made"]
    return budget


# ─── Command Line Parser ─────────────────────────────────────
def print_result(result: dict):
    # Print result strictly as JSON to stdout for OpenClaw to parse
    # Use ensure_ascii=True to avoid Windows codepage encoding errors when this
    # CLI is invoked from WSL interop or non-UTF8 consoles.
    print(json.dumps(result, indent=2, ensure_ascii=True))

def main():
    parser = argparse.ArgumentParser(description="BMAD CLI Wrapper for OpenClaw")
    subparsers = parser.add_subparsers(dest="command", required=True)
    
    # ─── Job Control ───
    p = subparsers.add_parser("submit_job", help="Submit a URL for processing")
    p.add_argument("url", help="YouTube URL")
    p.add_argument("--niche", default="auto")
    p.add_argument("--provider", default="gemini_cli")
    p.add_argument("--clips_per_video", type=int, default=None)

    # Back-compat alias (OpenClaw prompt may call `submit`)
    p = subparsers.add_parser("submit", help="Alias for submit_job")
    p.add_argument("url", help="YouTube URL")
    p.add_argument("--niche", default="auto")
    p.add_argument("--provider", default="gemini_cli")
    p.add_argument("--clips_per_video", type=int, default=None)

    p = subparsers.add_parser("rerun_job", help="Re-submit the same source URL from an existing job")
    p.add_argument("job_id")
    p.add_argument("--niche", default="auto")
    p.add_argument("--provider", default="gemini_cli")
    p.add_argument("--clips_per_video", type=int, default=None)
    
    p = subparsers.add_parser("get_job_status", help="Get job status")
    p.add_argument("job_id")
    
    p = subparsers.add_parser("list_jobs", help="List recent jobs")
    p.add_argument("--limit", type=int, default=20)
    
    p = subparsers.add_parser("wait_for_job", help="Wait for job to complete")
    p.add_argument("job_id")
    p.add_argument("--timeout", type=int, default=3600)

    # ─── Artifacts ───
    p = subparsers.add_parser("get_moments", help="Read moments.json")
    p.add_argument("job_id")
    
    p = subparsers.add_parser("get_outputs", help="List output files")
    p.add_argument("job_id")

    p = subparsers.add_parser("tail_log", help="Tail job.log")
    p.add_argument("job_id")
    p.add_argument("--lines", type=int, default=200)

    p = subparsers.add_parser("get_clip_text_pack", help="Read text pack")
    p.add_argument("job_id")

    # ─── Evaluation ───
    p = subparsers.add_parser("generate_text_pack", help="Synthesize text pack")
    p.add_argument("job_id")

    p = subparsers.add_parser("evaluate_clarity", help="Run Cold Viewer Test / Clarity Eval")
    p.add_argument("job_id")

    # ─── Upload ───
    p = subparsers.add_parser("upload_clip", help="Upload clip to YouTube")
    p.add_argument("job_id")
    p.add_argument("clip_no", type=int)
    p.add_argument("title")
    p.add_argument("--description", default="")
    p.add_argument("--tags", default="", help="Comma separated tags")
    p.add_argument("--privacy", default="private")

    # ─── Sources ───
    p = subparsers.add_parser("list_channel_uploads", help="Fetch RSS latest shorts from a channel")
    # Make channel_id optional to avoid hard failure in agent-driven calls.
    # If omitted, CLI falls back to settings.source.allowed_channel_ids.
    p.add_argument("channel_id", nargs="?", default=None)
    p.add_argument("--channel_id", dest="channel_id_opt", default=None)
    p.add_argument("--max_results", type=int, default=15)
    
    p = subparsers.add_parser("register_sources", help="Register parsed sources")
    p.add_argument("sources_json", help="JSON string of sources list")

    # ─── Video Meta ───
    p = subparsers.add_parser("probe_duration", help="Probe YouTube duration via yt-dlp")
    p.add_argument("url", help="YouTube URL")

    # ─── Orchestration ───
    p = subparsers.add_parser("daily_quota_run", help="Run autonomous loop")
    p.add_argument("--target", type=int, default=4, dest="target_uploads")
    p.add_argument("--channel", default="", dest="source_channel_id")
    p.add_argument("--max_source", type=int, default=20, dest="max_source_to_try")
    p.add_argument("--max_attempts", type=int, default=3, dest="max_attempts_per_source")
    p.add_argument("--max_jobs", type=int, default=40, dest="max_jobs_per_day")
    p.add_argument("--privacy", default="public", dest="upload_privacy")
    p.add_argument("--dry_run", action="store_true")

    # ─── Hardening ───
    p = subparsers.add_parser("health_check", help="Check BMAD system health")
    p = subparsers.add_parser("get_gemini_budget", help="Check Gemini API limits")

    p = subparsers.add_parser("list_uploads_today", help="List uploaded Shorts URLs for today")
    p.add_argument("--limit", type=int, default=20)

    p = subparsers.add_parser("llm_chat", help="Call LLM for small decisions")
    p.add_argument("--model", required=True)
    p.add_argument("--prompt", required=True)
    p.add_argument("--max_tokens", type=int, default=200)

    # ─── UI API helpers (avoid curl quoting issues) ───
    p = subparsers.add_parser("api_status_compact", help="GET /api/status_compact")
    p.add_argument("--base_url", default="http://127.0.0.1:5000")
    p.add_argument("--pending_limit", type=int, default=1)
    p.add_argument("--queue_limit", type=int, default=50)

    # Back-compat alias for common typo/legacy usage.
    p = subparsers.add_parser("api_status", help="Alias for api_status_compact")
    p.add_argument("--base_url", default="http://127.0.0.1:5000")
    p.add_argument("--pending_limit", type=int, default=1)
    p.add_argument("--queue_limit", type=int, default=50)

    p = subparsers.add_parser("api_history_compact", help="GET /api/history_compact")
    p.add_argument("--base_url", default="http://127.0.0.1:5000")
    p.add_argument("--limit", type=int, default=200)

    p = subparsers.add_parser("api_pending_clips", help="GET /api/v1/jobs/<job_id>/clips/pending")
    p.add_argument("job_id")
    p.add_argument("--base_url", default="http://127.0.0.1:5000")

    p = subparsers.add_parser("api_approve", help="POST /api/v1/jobs/<job_id>/approval")
    p.add_argument("job_id")
    p.add_argument("--clip_idx", type=int, required=True)
    p.add_argument("--base_url", default="http://127.0.0.1:5000")

    p = subparsers.add_parser("api_uploads", help="GET /api/v1/jobs/<job_id>/uploads")
    p.add_argument("job_id")
    p.add_argument("--base_url", default="http://127.0.0.1:5000")

    p = subparsers.add_parser("api_submit", help="POST /submit (UI submit endpoint)")
    p.add_argument("url")
    p.add_argument("--provider", default="gemini_cli")
    p.add_argument("--niche", default="auto")
    p.add_argument("--min_duration_sec", type=int, default=1800)
    p.add_argument("--base_url", default="http://127.0.0.1:5000")

    # --- Research governance ---
    p = subparsers.add_parser("research", help="Research proposal governance commands")
    p.add_argument("action", choices=["list", "show", "acc", "reject", "apply", "rollback", "diff", "dry-run", "ingest"])
    p.add_argument("proposal_id", nargs="?", default="")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--reason", default="")
    p.add_argument("--payload_file", default="", help="Path to research run payload JSON")
    p.add_argument("--payload_json", default="", help="Raw research run payload JSON")
    p.add_argument("--force_update", action="store_true", help="Allow ingest to update APPROVED/APPLIED proposals")
    
    args = parser.parse_args()
    
    try:
        # Route logic
        if args.command in ("submit_job", "submit"):
            res = bmad_submit_job(
                args.url,
                niche=args.niche,
                provider=args.provider,
                clips_per_video=args.clips_per_video,
            )
        elif args.command == "rerun_job":
            res = bmad_rerun_job(
                args.job_id,
                niche=args.niche,
                provider=args.provider,
                clips_per_video=args.clips_per_video,
            )
        elif args.command == "get_job_status":
            res = bmad_get_job_status(args.job_id)
        elif args.command == "list_jobs":
            res = bmad_list_jobs(args.limit)
        elif args.command == "wait_for_job":
            res = bmad_wait_for_job(args.job_id, timeout_sec=args.timeout)
            
        elif args.command == "get_moments":
            res = bmad_get_moments(args.job_id)
        elif args.command == "get_outputs":
            res = bmad_get_outputs(args.job_id)
        elif args.command == "tail_log":
            res = bmad_tail_log(args.job_id, lines=args.lines)
        elif args.command == "get_clip_text_pack":
            res = bmad_get_clip_text_pack(args.job_id)
            
        elif args.command == "generate_text_pack":
            res = bmad_generate_text_pack(args.job_id)
        elif args.command == "evaluate_clarity":
            res = bmad_evaluate_clarity(args.job_id)
            
        elif args.command == "upload_clip":
            tag_list = [t.strip() for t in args.tags.split(",") if t.strip()] if args.tags else []
            res = bmad_upload_clip_to_youtube(args.job_id, args.clip_no, args.title, args.description, tag_list, args.privacy)
            
        elif args.command == "list_channel_uploads":
            raw_id = (args.channel_id or getattr(args, "channel_id_opt", None) or "").strip()
            if raw_id:
                single = yt_list_new_uploads(raw_id, max_results=args.max_results)
                # Normalize for OpenClaw: avoid hard "error" key for discover loops.
                if isinstance(single, dict) and "error" in single:
                    res = {
                        "items": [],
                        "count": 0,
                        "channel_id": raw_id,
                        "warning": single.get("error"),
                    }
                else:
                    res = single
            else:
                ch_ids = _load_allowed_channel_ids()
                if not ch_ids:
                    res = {
                        "items": [],
                        "count": 0,
                        "warning": "channel_id_missing_and_no_allowed_channel_ids",
                    }
                else:
                    merged = []
                    channels = []
                    for cid in ch_ids:
                        one = yt_list_new_uploads(cid, max_results=args.max_results)
                        items = (one or {}).get("items", []) if isinstance(one, dict) else []
                        merged.extend(items)
                        channels.append({
                            "channel_id": cid,
                            "count": len(items),
                            "warning": (one or {}).get("warning") if isinstance(one, dict) else "invalid_response",
                            "source": (one or {}).get("source") if isinstance(one, dict) else None,
                        })
                    res = {
                        "items": merged,
                        "count": len(merged),
                        "channels": channels,
                    }
        elif args.command == "register_sources":
            parsed_sources = json.loads(args.sources_json)
            res = bmad_register_sources(parsed_sources)

        elif args.command == "probe_duration":
            # Use yt-dlp metadata without downloading.
            try:
                p = subprocess.run(
                    [
                        "yt-dlp",
                        "--skip-download",
                        "--no-warnings",
                        "--dump-single-json",
                        args.url,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                if p.returncode != 0:
                    raise RuntimeError((p.stderr or p.stdout or '').strip())

                raw = (p.stdout or '').strip()
                # yt-dlp may emit multiple lines in some cases
                last_json = None
                for line in raw.splitlines()[::-1]:
                    line = line.strip()
                    if line.startswith('{') and line.endswith('}'):
                        last_json = line
                        break
                obj = json.loads(last_json or raw)
                dur = obj.get('duration')
                res = {
                    "url": args.url,
                    "title": obj.get('title'),
                    "channel": obj.get('uploader') or obj.get('channel'),
                    "duration_sec": int(dur) if dur is not None else None,
                    "duration_min": round((int(dur) / 60.0), 2) if dur is not None else None,
                }
            except FileNotFoundError:
                res = {"error": "yt-dlp not found on PATH", "url": args.url}
            except Exception as e:
                res = {"error": str(e), "url": args.url}
            
        elif args.command == "daily_quota_run":
            res = bmad_daily_quota_run(
                target_uploads=args.target_uploads,
                source_channel_id=args.source_channel_id,
                max_source_to_try=args.max_source_to_try,
                max_attempts_per_source=args.max_attempts_per_source,
                max_jobs_per_day=args.max_jobs_per_day,
                upload_privacy=args.upload_privacy,
                dry_run=args.dry_run
            )

        elif args.command == "list_uploads_today":
            uploads = db.list_uploads(limit=args.limit)
            # Attach Shorts URL
            for u in uploads:
                vid = u.get("youtube_video_id")
                if vid:
                    u["url"] = f"https://youtube.com/shorts/{vid}"
            res = {"date": __import__("datetime").datetime.now().strftime("%Y-%m-%d"), "uploads": uploads}

        elif args.command == "llm_chat":
            res = bmad_llm_chat(args.model, args.prompt, max_tokens=args.max_tokens)

        elif args.command in ("api_status_compact", "api_status"):
            q = urlencode({"pending_limit": args.pending_limit, "queue_limit": args.queue_limit})
            res = _api_json(args.base_url, f"/api/status_compact?{q}")

        elif args.command == "api_history_compact":
            q = urlencode({"limit": args.limit})
            res = _api_json(args.base_url, f"/api/history_compact?{q}")

        elif args.command == "api_pending_clips":
            res = _api_json(args.base_url, f"/api/v1/jobs/{args.job_id}/clips/pending")
            res = _sync_pending_for_openclaw(res)

        elif args.command == "api_approve":
            res = _api_json(
                args.base_url,
                f"/api/v1/jobs/{args.job_id}/approval",
                method="POST",
                payload={"approved_clips": [int(args.clip_idx)]},
            )

        elif args.command == "api_uploads":
            res = _api_json(args.base_url, f"/api/v1/jobs/{args.job_id}/uploads")

        elif args.command == "api_submit":
            res = _api_json(
                args.base_url,
                "/submit",
                method="POST",
                payload={
                    "url": args.url,
                    "provider": args.provider,
                    "niche": args.niche,
                    "min_duration_sec": int(args.min_duration_sec),
                },
            )

        elif args.command == "research":
            act = str(args.action or "").strip().lower()
            pid = str(args.proposal_id or "").strip()
            if act == "list":
                res = research_list_proposals(limit=args.limit)
            elif act == "show":
                if not pid:
                    raise ValueError("proposal_id is required for research show")
                res = research_show_proposal(pid)
            elif act == "acc":
                if not pid:
                    raise ValueError("proposal_id is required for research acc")
                res = research_approve_proposal(pid)
            elif act == "reject":
                if not pid:
                    raise ValueError("proposal_id is required for research reject")
                res = research_reject_proposal(pid, reason=args.reason)
            elif act == "apply":
                if not pid:
                    raise ValueError("proposal_id is required for research apply")
                res = research_apply_proposal(pid)
            elif act == "rollback":
                if not pid:
                    raise ValueError("proposal_id is required for research rollback")
                res = research_rollback_proposal(pid)
            elif act == "diff":
                if not pid:
                    raise ValueError("proposal_id is required for research diff")
                res = research_diff_proposal(pid)
            elif act == "dry-run":
                if not pid:
                    raise ValueError("proposal_id is required for research dry-run")
                res = research_dry_run_apply(pid)
            elif act == "ingest":
                raw_json = ""
                if str(args.payload_file or "").strip():
                    raw_json = Path(str(args.payload_file).strip()).read_text(encoding="utf-8")
                elif str(args.payload_json or "").strip():
                    raw_json = str(args.payload_json).strip()
                else:
                    raise ValueError("payload required: pass --payload_file or --payload_json")
                payload = json.loads(raw_json)
                if args.force_update:
                    payload["force_update"] = True
                res = research_ingest_run(payload)
            else:
                raise ValueError(f"unsupported research action: {act}")
            
        elif args.command == "health_check":
            res = bmad_health_check()
        elif args.command == "get_gemini_budget":
            res = bmad_get_gemini_budget()
            
        # Success output
        print_result(res)
        
    except Exception as e:
        print_result({"error": str(e), "command": args.command})
        sys.exit(1)

if __name__ == "__main__":
    main()
