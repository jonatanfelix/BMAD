from flask import Flask, render_template, request, jsonify, send_from_directory
from flask_socketio import SocketIO, emit
from flask_cors import CORS
from pathlib import Path
import yaml
import sys
import logging
import json
import time
import socket
import webbrowser
import threading
import subprocess
from dotenv import load_dotenv

# Fix UTF-8 encoding for Windows console (emojis)
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

load_dotenv()

# Add project root to path for module imports
root_dir = Path(__file__).parent.parent
sys.path.append(str(root_dir))

from ui.jobstore import JobStore
from modules.queue_manager import QueueManager
from modules.config import ConfigMerger
from modules.bot_manager import BotManager
from modules.youtube_autotrigger import ensure_autotrigger_running

# Static assets (React build)
static_folder = root_dir / "ui" / "static"

# IMPORTANT:
# Do NOT use static_url_path='' here.
# Flask's built-in catch-all static route can shadow variable API routes (e.g. /api/v1/jobs/<job_id>/...).
# We serve the SPA and its assets explicitly via send_from_directory below.
app = Flask(__name__, static_folder=None)
app.config['SECRET_KEY'] = 'bmad-secret-key-change-in-production'

# Enable CORS for all domains
print("=" * 60)
print(">>> INITIALIZING FLASK-CORS <<<")
cors = CORS(app, resources={r"/*": {"origins": "*"}})
print(f">>> CORS INITIALIZED: {cors}")
print("=" * 60)

socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')
print(f">>> SocketIO INITIALIZED")
print("=" * 60)

# Configuration Paths
CONFIG_PATH = root_dir / "config" / "app_config.yaml"
QUEUE_FILE = root_dir / "runtime" / "queue.txt"
HISTORY_FILE = root_dir / "runtime" / "history.txt"
JOBS_DIR = root_dir / "runtime" / "jobs"

# Ensure runtime dirs exist
JOBS_DIR.mkdir(parents=True, exist_ok=True)

import os

def expand_env_vars(config):
    """Recursively expand environment variables in string values."""
    if isinstance(config, dict):
        return {k: expand_env_vars(v) for k, v in config.items()}
    elif isinstance(config, list):
        return [expand_env_vars(v) for v in config]
    elif isinstance(config, str):
        return os.path.expandvars(config)
    else:
        return config

def load_config():
    if not CONFIG_PATH.exists():
        return {}
    raw_config = yaml.safe_load(CONFIG_PATH.read_text(encoding='utf-8'))
    return expand_env_vars(raw_config)

# Initialize JobStore and QueueManager
# Use queue.txt for the queue manifest
job_store = JobStore(str(root_dir / "runtime" / "queue.txt"))
queue_manager = QueueManager(root_dir / "runtime")

# ============ In-Memory State ============
# Tracks the currently running job (if any)
# ============ In-Memory State ============
# Tracks currently running jobs: keyed by job_id
active_jobs = {}
bot_manager = None # Global instance


# ============ Socket.IO Events ============
@socketio.on('connect')
def handle_connect():
    print(f'✅ Client connected: {request.sid}')
    emit('status', {'msg': 'Connected to BMAD Server'})
    
    # Send current state to newly connected client
    # Send current state of all active jobs
    emit('job_state_sync', {'jobs': list(active_jobs.values())})


@socketio.on('disconnect')
def handle_disconnect():
    print(f'🔌 Client disconnected: {request.sid}')

@socketio.on('worker_log')
def handle_worker_log(data):
    """Relay worker logs to all dashboard clients."""
    emit('job_log', data, broadcast=True)

@socketio.on('worker_progress')
def handle_worker_progress(data):
    """Handle progress updates from worker."""
    """Handle progress updates from worker."""
    job_id = data.get('job_id')
    if job_id:
        if job_id not in active_jobs:
            active_jobs[job_id] = {
                'job_id': job_id,
                'url': data.get('url', 'Unknown'),
                'started_at': time.time()
            }
        
        active_jobs[job_id].update({
            'progress': data.get('progress', 0),
            'stage': data.get('stage', 'PROCESSING'),
            'status': 'RUNNING',
            'last_update': time.time()
        })
    
    # Broadcast to all clients
    emit('job_progress', data, broadcast=True)

@socketio.on('worker_state')
@socketio.on('worker_state')
def handle_worker_state(data):
    """Handle job state changes (START, COMPLETED, FAILED)."""
    job_id = data.get('job_id')
    status = data.get('status')
    
    if not job_id:
        return

    if status == 'RUNNING' or status == 'STARTED':
        # Init or update
        if job_id not in active_jobs:
             active_jobs[job_id] = {}
             
        active_jobs[job_id].update({
            'job_id': job_id,
            'url': data.get('url', active_jobs[job_id].get('url', 'Processing...')),
            'status': 'RUNNING',
            'progress': 0,
            'stage': 'INITIALIZING',
            'started_at': active_jobs[job_id].get('started_at', time.time())
        })

    elif status == 'COMPLETED' or status == 'FAILED':
        # Remove from active jobs after short delay or mark as done?
        # Better to keep it as DONE for a bit so UI sees it, then client clears.
        # But backend should probably stop tracking eventually.
        # For now, mark as done in memory.
        if job_id in active_jobs:
             active_jobs[job_id].update({
                 'status': status,
                 'progress': 100 if status == 'COMPLETED' else active_jobs[job_id].get('progress', 0),
                 'stage': 'DONE'
             })
             # Optional: Schedule cleanup of this key?
    else:
        # Update existing
        if job_id in active_jobs:
            active_jobs[job_id].update(data)
    
    # Broadcast state change
    emit('job_state', data, broadcast=True)

def load_history(limit=50):
    """Load job history from file."""
    if not HISTORY_FILE.exists():
        return []
        
    history = []
    try:
        lines = HISTORY_FILE.read_text(encoding='utf-8').strip().split('\n')
        # Parse from end (newest first)
        for line in reversed(lines):
            try:
                if not line.strip(): continue
                # Format: timestamp # json_data
                parts = line.split('#', 1)
                if len(parts) < 2: continue
                
                data = json.loads(parts[1])
                history.append(data)
                
                if len(history) >= limit:
                    break
            except:
                continue
    except Exception as e:
        print(f"Error loading history: {e}")
        
    return history

# ============ Bot Callbacks ============

def get_system_stats():
    """Callback for Telegram /status."""
    try:
        queue_len = len(queue_manager.get_queue()) if hasattr(queue_manager, 'get_queue') else 0
        active_count = len(active_jobs)
        
        txt = f"🟢 **System Online**\n"
        txt += f"📋 Queue: {queue_len}\n"
        txt += f"🔥 Active Jobs: {active_count}\n\n"
        
        for job_id, data in active_jobs.items():
            progress = data.get('progress', 0)
            status = data.get('status', 'RUNNING')
            url = data.get('url', 'Unknown')
            txt += f"🔹 `{job_id}`: {status} ({progress}%)\n"
            
        return txt
    except Exception as e:
        return f"Error getting stats: {e}"

def submit_job_via_bot(url, chat_id=None):
    """Callback for Telegram /upload."""
    try:
        # Default options
        options = {
            "provider": "groq", 
            "source": "telegram",
            "skip_subs": False,
            "telegram_chat_id": chat_id # Mark for log forwarding
        }

        job_record = job_store.create_job(url, url, options=options)
        real_job_id = job_record['id']
        
        # Start Worker Thread
        threading.Thread(target=run_wrapper, args=(url, "groq", None, False, real_job_id, chat_id), daemon=True).start()
        
        return real_job_id
    except Exception as e:
        return f"Error: {e}"

# ============ HTTP Routes ============

# ============ OpenClaw Approval API ============

@app.route('/api/v1/jobs/<job_id>/clips/pending', methods=['GET'])
def api_get_pending_clips(job_id):
    """[OpenClaw] Get clips waiting for approval and their transcripts."""
    job_dir = JOBS_DIR / job_id
    if not job_dir.exists():
        return jsonify({"error": "Job not found"}), 404
        
    state_file = job_dir / "state.json"
    if not state_file.exists():
        return jsonify({"error": "state.json not found"}), 404
        
    try:
        with open(state_file, 'r', encoding='utf-8') as f:
            state = json.load(f)
            
        approval_stage = state.get("stages", {}).get("APPROVAL", {})
        approval_status = approval_stage.get("status")
        if approval_status != "WAITING":
            return jsonify({"error": f"Job is not WAITING for approval (status: {approval_status})"}), 400

        # Prefer clips already captured by runner.py in APPROVAL.WAITING.
        waiting_result = approval_stage.get("result", {}) or {}
        waiting_clips = waiting_result.get("clips") or []
        gated_out = waiting_result.get("gated_out") or []

        # Load moments.json as a transcript fallback (if present)
        moments_file = job_dir / "moments.json"
        moments_data = []
        if moments_file.exists():
            try:
                with open(moments_file, 'r', encoding='utf-8') as f:
                    moments_data = json.load(f).get("moments", [])
            except Exception:
                moments_data = []

        # Optional: enrich with pre/post context from clip_text_pack.json (if present)
        # Keep context bounded to avoid payload bloat.
        MAX_CONTEXT_CHARS = 800
        pack_by_no = {}
        try:
            pack_path = job_dir / "clip_text_pack.json"
            if pack_path.exists():
                pack = json.loads(pack_path.read_text(encoding="utf-8"))
                for c in (pack.get("clips") or []):
                    try:
                        no = int(c.get("clip_no"))
                    except Exception:
                        continue
                    pack_by_no[no] = c
        except Exception:
            pack_by_no = {}

        response_clips = []
        for clip in waiting_clips:
            idx = clip.get('clip_idx')
            file_moment = None

            # Transcript priority:
            # 1) moment.transcript embedded by runner
            # 2) moments.json segments joined
            transcript = ""
            moment = clip.get('moment') or {}
            if isinstance(moment, dict):
                transcript = str(moment.get('transcript') or "").strip()

            if not transcript:
                for m in moments_data:
                    if m.get('clip_idx') == idx or m.get('index') == idx:
                        file_moment = m
                        texts = [s.get('text', '') for s in m.get('segments', [])]
                        transcript = " ".join(texts).strip()
                        break

            if file_moment is None:
                for m in moments_data:
                    if m.get('clip_idx') == idx or m.get('index') == idx:
                        file_moment = m
                        break

            path_val = clip.get('path')

            # Candidate-level hook from moment-selection pipeline (if available)
            candidate_hook_text = None
            candidate_hook_source = None
            llm_hook_score = None
            llm_verdict = None
            llm_signals = []
            candidate_title = None
            clip_niche = None
            if isinstance(moment, dict):
                candidate_hook_text = moment.get("hook_text")
                candidate_hook_source = moment.get("hook_source")
                llm_hook_score = moment.get("llm_hook_score")
                llm_verdict = moment.get("llm_verdict")
                candidate_title = moment.get("candidate_title")
                clip_niche = moment.get("niche")

                # Stable API shape: llm_signals is always list[str]
                raw_sig = moment.get("llm_signals", [])
                if isinstance(raw_sig, list):
                    llm_signals = [str(x).strip() for x in raw_sig if str(x).strip()]
                elif isinstance(raw_sig, dict):
                    llm_signals = [
                        str(k).strip()
                        for k, v in raw_sig.items()
                        if (float(v) > 0.0 if isinstance(v, (int, float)) else bool(v)) and str(k).strip()
                    ]
                elif raw_sig:
                    llm_signals = [str(raw_sig).strip()]
                else:
                    llm_signals = []

            # Fallback to moments.json metadata when approval moment dict is partial.
            # NOTE: moments.json is a persisted snapshot (can be slightly stale while a job
            # is still progressing). This fallback is intentional for read-only approval UI/
            # OpenClaw context enrichment, and must not be used for write-sensitive decisions.
            if isinstance(file_moment, dict):
                if candidate_hook_text is None:
                    candidate_hook_text = file_moment.get("hook_text")
                if candidate_hook_source is None:
                    candidate_hook_source = file_moment.get("hook_source")
                if llm_hook_score is None:
                    llm_hook_score = file_moment.get("llm_hook_score")
                if llm_verdict is None:
                    llm_verdict = file_moment.get("llm_verdict")
                if not llm_signals:
                    raw_sig = file_moment.get("llm_signals", [])
                    if isinstance(raw_sig, list):
                        llm_signals = [str(x).strip() for x in raw_sig if str(x).strip()]
                    elif isinstance(raw_sig, dict):
                        llm_signals = [
                            str(k).strip()
                            for k, v in raw_sig.items()
                            if (float(v) > 0.0 if isinstance(v, (int, float)) else bool(v)) and str(k).strip()
                        ]
                    elif raw_sig:
                        llm_signals = [str(raw_sig).strip()]
                if candidate_title is None:
                    candidate_title = file_moment.get("candidate_title")
                if clip_niche is None:
                    clip_niche = file_moment.get("niche")

            # Render-level subtitle hook overlay metadata from SUBTITLE_<idx> stage
            subtitle_hook_meta = None
            subtitle_hook_meta_pending = True
            subtitle_hook_meta_status = "PENDING"
            try:
                stage_key = f"SUBTITLE_{int(idx)}"
                sub_stage = (state.get("stages", {}) or {}).get(stage_key, {}) or {}
                sub_status = str(sub_stage.get("status") or "").upper()
                sub_result = sub_stage.get("result") or {}
                raw_meta = sub_result.get("hook_overlay_meta") if isinstance(sub_result, dict) else None
                if isinstance(raw_meta, dict):
                    subtitle_hook_meta = {
                        "source": raw_meta.get("source"),
                        "hook_text": raw_meta.get("hook_text"),
                        "hook_density_score": raw_meta.get("hook_density_score"),
                        "hook_phrase_start": raw_meta.get("hook_phrase_start"),
                        "hook_phrase_end": raw_meta.get("hook_phrase_end"),
                        "overlay_display_start": raw_meta.get("overlay_display_start"),
                        "overlay_display_end": raw_meta.get("overlay_display_end"),
                        "hint_alignment_score": raw_meta.get("hint_alignment_score"),
                    }
                    subtitle_hook_meta_pending = False
                    subtitle_hook_meta_status = "AVAILABLE"
                else:
                    # Explicit null-state contract for consumers:
                    # - PENDING: subtitle render not finished yet
                    # - UNAVAILABLE: subtitle stage finished but no metadata written
                    if sub_status in ("DONE", "FAILED", "SKIPPED"):
                        subtitle_hook_meta_pending = False
                        subtitle_hook_meta_status = "UNAVAILABLE"
                    else:
                        subtitle_hook_meta_pending = True
                        subtitle_hook_meta_status = "PENDING"
            except Exception:
                subtitle_hook_meta = None
                subtitle_hook_meta_pending = True
                subtitle_hook_meta_status = "PENDING"

            out_clip = {
                "clip_idx": idx,
                "path": str(Path(path_val).name) if path_val else None,
                "transcript": transcript or "No transcript found",

                # Upload gate (pre-approval)
                "upload_gate": clip.get("upload_gate"),

                # Optional context (when available)
                "pre_context": None,
                "post_context": None,

                # Hook metadata chain (selection -> render)
                "hook_text_candidate": candidate_hook_text,
                "hook_source_candidate": candidate_hook_source,
                "llm_hook_score": llm_hook_score,
                "llm_verdict": llm_verdict,
                "llm_signals": llm_signals,
                "candidate_title": candidate_title,
                "niche": clip_niche,
                "hook_overlay_meta": subtitle_hook_meta,
                "hook_overlay_meta_pending": subtitle_hook_meta_pending,
                "hook_overlay_meta_status": subtitle_hook_meta_status,
            }

            try:
                idx_int = int(idx) if idx is not None else None
            except Exception:
                idx_int = None
            if idx_int is not None and idx_int in pack_by_no:
                c = pack_by_no[idx_int]
                pre = (c.get("pre_context") or "").strip()
                post = (c.get("post_context") or "").strip()
                out_clip["pre_context"] = (pre[:MAX_CONTEXT_CHARS] if pre else None)
                out_clip["post_context"] = (post[:MAX_CONTEXT_CHARS] if post else None)

            response_clips.append(out_clip)

        return jsonify({"job_id": job_id, "clips": response_clips, "gated_out": gated_out})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/v1/jobs/<job_id>/approval', methods=['POST'])
def api_submit_approval(job_id):
    """[OpenClaw] Submit KEEP/DELETE decisions and resume job."""
    data = request.get_json(silent=True)

    approved_clips = None
    if isinstance(data, dict) and 'approved_clips' in data:
        approved_clips = data.get('approved_clips')
    else:
        # Support form-encoded submissions to make shell/curl simpler:
        # - approved_clips=1,3,5
        # - approved_clips_json=[1,3]
        raw = request.values.get('approved_clips')
        raw_json = request.values.get('approved_clips_json')
        if raw_json:
            try:
                approved_clips = json.loads(raw_json)
            except Exception:
                approved_clips = None
        elif raw:
            try:
                approved_clips = [int(x.strip()) for x in str(raw).split(',') if x.strip()]
            except Exception:
                approved_clips = None

    if approved_clips is None:
        return jsonify({"error": "Missing approved_clips. Provide JSON {approved_clips:[...]} or form approved_clips=1,3"}), 400

    # Normalize to list[int]
    try:
        approved_clips = [int(x) for x in approved_clips]
    except Exception:
        return jsonify({"error": "approved_clips must be a list of integers"}), 400
    
    job_dir = JOBS_DIR / job_id
    state_file = job_dir / "state.json"
    if not state_file.exists():
        return jsonify({"error": "Job state not found"}), 404
        
    try:
        from modules.utils import StateManager
        state_mgr = StateManager(job_dir)
        state = state_mgr.load()

        approval_stage = state.get('stages', {}).get('APPROVAL', {})
        if approval_stage.get('status') not in ('WAITING', 'APPROVED'):
            return jsonify({"error": "Job is not waiting for approval"}), 400

        # Preserve the clip list written by runner.py in APPROVAL.WAITING (or existing APPROVED), and attach selection.
        existing_result = approval_stage.get('result', {}) or {}
        approval_data = dict(existing_result)
        approval_data.update({
            "manual_approval": True,
            "approved_at": time.time(),
            "approved_list": approved_clips,
            # Keep a copy for client visibility
            "approved_clips": approved_clips,
            "approver": "OpenClaw REST API",
        })
        state_mgr.update_stage("APPROVAL", "APPROVED", approval_data)

        # Resume upload step in a background Python process.
        # We intentionally call upload_approved_clips() directly so we do not require the original URL.
        import subprocess
        cmd = [
            sys.executable,
            "-c",
            (
                "from runner import load_config, upload_approved_clips; "
                "cfg=load_config(); "
                f"upload_approved_clips('{job_id}', cfg)"
            ),
        ]
        subprocess.Popen(cmd, cwd=str(root_dir))

        return jsonify({
            "success": True,
            "message": f"Approval saved for {len(approved_clips)} clips. Resuming upload for Job {job_id} in background..."
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/v1/jobs/<job_id>/clarity_report', methods=['GET'])
def api_get_clarity_report(job_id):
    """[OpenClaw] Get (or generate) clarity_report.json for a job.

    Uses BMAD's Gemini-based evaluator (bmad_mcp.tools.evaluation).
    """
    job_dir = JOBS_DIR / job_id
    if not job_dir.exists():
        return jsonify({"error": "Job not found"}), 404

    report_path = job_dir / "clarity_report.json"
    if report_path.exists():
        try:
            return jsonify(json.loads(report_path.read_text(encoding='utf-8')))
        except Exception as e:
            return jsonify({"error": f"Failed to read clarity_report.json: {e}"}), 500

    # If report is not present, generate asynchronously to avoid blocking HTTP clients.
    lock_path = job_dir / "clarity_report.lock"
    pid_path = job_dir / "clarity_report.pid"

    try:
        if not lock_path.exists():
            lock_path.write_text(str(time.time()), encoding='utf-8')
            try:
                import subprocess
                cmd = [
                    sys.executable,
                    "-c",
                    (
                        "from bmad_mcp.tools.evaluation import bmad_evaluate_clarity; "
                        f"bmad_evaluate_clarity('{job_id}')"
                    ),
                ]
                p = subprocess.Popen(cmd, cwd=str(root_dir))
                pid_path.write_text(str(p.pid), encoding='utf-8')
            except Exception:
                # Cleanup lock if spawn failed
                try:
                    lock_path.unlink()
                except Exception:
                    pass
                raise

        return jsonify({
            "job_id": job_id,
            "status": "running",
            "message": "clarity_report generation started; retry this endpoint shortly",
        }), 202
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/v1/jobs/<job_id>/uploads', methods=['GET'])
def api_get_job_uploads(job_id):
    """[OpenClaw] List uploaded Shorts URLs for a job."""
    try:
        from bmad_mcp import db as mcp_db
        uploads = mcp_db.list_uploads_for_job(job_id)
        for u in uploads:
            vid = u.get('youtube_video_id')
            if vid:
                u['url'] = f"https://youtube.com/shorts/{vid}"
        return jsonify({"job_id": job_id, "uploads": uploads})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ---- Compatibility aliases (non-versioned paths) ----
# Some clients/environments may have routing constraints; provide stable /api/* aliases.

@app.route('/api/jobs/<job_id>/clips/pending', methods=['GET'])
def api_get_pending_clips_alias(job_id):
    return api_get_pending_clips(job_id)


@app.route('/api/jobs/<job_id>/clarity_report', methods=['GET'])
def api_get_clarity_report_alias(job_id):
    return api_get_clarity_report(job_id)


@app.route('/api/jobs/<job_id>/uploads', methods=['GET'])
def api_get_job_uploads_alias(job_id):
    return api_get_job_uploads(job_id)


@app.route('/api/jobs/<job_id>/approval', methods=['POST'])
def api_submit_approval_alias(job_id):
    return api_submit_approval(job_id)


@app.route('/hello_debug')
def hello_debug():
    return "HELLO_DEBUG_CONFIRMED"

@app.route('/')
def index():
    """Serve the React dashboard."""
    try:
        return send_from_directory(static_folder, 'index.html')
    except Exception as e:
        app.logger.error(f"Failed to serve index.html: {e}")
        return f"Internal Server Error: {e}", 500


@app.route('/<path:filename>')
def serve_spa_assets(filename):
    """Serve SPA static files without shadowing API routes."""
    # Never attempt to serve API paths as files
    if filename.startswith('api/'):
        return jsonify({'error': 'Not found'}), 404

    # Serve actual asset if present, otherwise fall back to SPA entry
    try:
        target = static_folder / filename
        if target.exists() and target.is_file():
            return send_from_directory(static_folder, filename)
        return send_from_directory(static_folder, 'index.html')
    except Exception:
        return jsonify({'error': 'Not found'}), 404

def run_wrapper(url_arg=None, provider_arg=None, profile_arg=None, skip_subs_arg=False, niche_arg="auto", preset_job_id=None, telegram_chat_id=None):
    """
    Wrapper to run job in thread.
    Arguments allow calling from Route (using request context vars if needed) OR from Bot (explicit args).
    """
    # If called from Thread (via Bot), args are passed.
    # If called from submit_job route, we need to handle context or pass args explicitly.
    # To keep it simple, we modify submit_job to passing args to Thread too.
    
    # Resolving args (if None, checking if we can get them? No, better pass explicitly).
    
    real_job_id = preset_job_id
    url = url_arg
    
    try:
        from runner import run_job
        import runner
        import sys
        import os
        pass
        
        def ui_callback(stage, percent):
            # Update local state so /api/status works
            if real_job_id not in active_jobs:
                active_jobs[real_job_id] = {'job_id': real_job_id, 'url': url, 'started_at': time.time()}
            
            # Identify if V2 is enabled from config (lazy check since job_config is defined later)
            v2_enabled = False
            try:
                base_info = load_config()
                v2_enabled = base_info.get('smart_v2', {}).get('enabled', False)
            except:
                pass
                
            active_jobs[real_job_id].update({
                'stage': stage,
                'progress': percent,
                'status': 'RUNNING',
                'is_v2': v2_enabled
            })
            
            # Broadcast to clients
            socketio.emit('worker_progress', {
                'job_id': real_job_id,
                'stage': stage,
                'progress': percent,
                'url': url
            })
        
        def log_callback(log_entry):
            # log_entry is dict from CallbackHandler or string
            payload = {}
            if isinstance(log_entry, dict):
                payload = log_entry
            else:
                payload = {'message': str(log_entry)}
            
            # INJECT JOB ID so frontend knows which job this log belongs to
            payload['job_id'] = real_job_id
            socketio.emit('log', payload)
            
            # Forward to Telegram if Chat ID exists
            if telegram_chat_id and bot_manager:
                bot_manager.send_log(telegram_chat_id, payload.get('message', ''))

        # Reload config and Merge
        base_config = load_config()
        
        # FORCE MERGE MANUALLY (Debug/Fix)
        try:
            requested_provider = provider_arg
            if requested_provider:
                if 'settings' not in base_config: base_config['settings'] = {}
                if 'moment_selection' not in base_config['settings']: base_config['settings']['moment_selection'] = {}
                base_config['settings']['moment_selection']['provider'] = requested_provider
        except Exception as e:
            print(f"Merge Error: {e}")
        
        job_config = base_config
        
        # INJECT BOT MANAGER into config so runner can use it
        if bot_manager:
            job_config['bot_manager'] = bot_manager
            
        success = run_job(url, real_job_id, job_config, status_callback=ui_callback, log_callback=log_callback, niche=niche_arg)
        
        if success == "WAITING_APPROVAL":
             print(f"⏸️ Job {real_job_id} paused for approval.")
             # Update state, don't clear it yet
             if real_job_id in active_jobs:
                 active_jobs[real_job_id]['status'] = 'WAITING_APPROVAL'
             
             socketio.emit('worker_state', {'job_id': real_job_id, 'status': 'WAITING_APPROVAL'})
             
        else:
            # Handle COMPLETED or FAILED
            final_status = 'COMPLETED' if success else 'FAILED'
            print(f"Job {real_job_id} finished with status: {final_status}.")
            
            if real_job_id in active_jobs:
                active_jobs[real_job_id]['status'] = final_status
                if success:
                    active_jobs[real_job_id]['progress'] = 100
                    active_jobs[real_job_id]['stage'] = 'DONE'
                
                socketio.emit('worker_state', active_jobs[real_job_id])
            
            # Extract metadata from state file
            metadata = {}
            try:
                print(f"[METADATA DEBUG] Extracting metadata for {real_job_id}")
                from modules.utils import StateManager
                job_dir_path = Path(job_config['paths']['output_dir']) / real_job_id
                print(f"[METADATA DEBUG] Job dir path: {job_dir_path}")
                if job_dir_path.exists():
                    state_mgr = StateManager(job_dir_path)
                    state = state_mgr.load()
                    print(f"[METADATA DEBUG] State loaded successfully")
                    
                    # Get video title and channel from DOWNLOAD stage
                    download_stage = state.get('stages', {}).get('DOWNLOAD', {})
                    download_result = download_stage.get('result', {})
                    print(f"[METADATA DEBUG] Download result: {download_result}")
                    metadata['title'] = download_result.get('title', 'Unknown')
                    metadata['channel'] = download_result.get('uploader', download_result.get('channel', 'Unknown'))
                    
                    # Add log path
                    log_file = job_dir_path / 'job.log'
                    if log_file.exists():
                        metadata['log_path'] = str(log_file)
                    print(f"[METADATA DEBUG] Final metadata: {metadata}")
            except Exception as e:
                print(f"[METADATA ERROR] Could not extract metadata: {e}")
                import traceback
                traceback.print_exc()
            
            # Archive to History
            queue_manager.archive_job(url, options, final_status, real_job_id, metadata)
            
            # Clear active state
            # Clear active state for this job
            if real_job_id in active_jobs:
                 del active_jobs[real_job_id]

    except Exception as e:
        print(f"❌ Job {real_job_id} wrapper error: {e}")
        # Ensure active_job_state is defined or use a default
        active_job_state = active_jobs.get(real_job_id, {'job_id': real_job_id, 'status': 'FAILED', 'url': url})
        active_job_state['status'] = 'FAILED'
        socketio.emit('worker_state', active_job_state)
        
        # Try to extract metadata even for failed jobs
        metadata = {}
        try:
            from modules.utils import StateManager
            # Use job_config for output_dir if available, otherwise default
            output_dir_path = job_config.get('paths', {}).get('output_dir', JOBS_DIR)
            job_dir_path = Path(output_dir_path) / real_job_id
            if job_dir_path.exists():
                state_mgr = StateManager(job_dir_path)
                state = state_mgr.load()
                download_stage = state.get('stages', {}).get('DOWNLOAD', {})
                download_result = download_stage.get('result', {})
                metadata['title'] = download_result.get('title', 'Unknown')
                metadata['channel'] = download_result.get('uploader', download_result.get('channel', 'Unknown'))
                log_file = job_dir_path / 'job.log'
                if log_file.exists():
                    metadata['log_path'] = str(log_file)
        except:
            pass
            
        # Archive as failed
        queue_manager.archive_job(url, options, 'FAILED', real_job_id, metadata)
        socketio.emit('worker_state', {'job_id': real_job_id, 'status': 'FAILED', 'error': str(e)})
        # Also reset state if wrapper crashes
        if real_job_id in active_jobs:
             del active_jobs[real_job_id]

@app.route('/submit', methods=['POST'])
def submit_job():
    """Submit a new job to the queue."""
    try:
        # REMOVED: Debug file write to hardcoded path

           
        data = request.json if request.is_json else request.form
        url = data.get('url')
        provider = data.get('provider', 'gemini_cli')
        profile = data.get('youtube_profile')
        skip_subs = data.get('skip_subs', False)
        niche = data.get('niche', 'auto')

        # Optional: minimum source duration gate (seconds)
        min_duration_sec = data.get('min_duration_sec')
        try:
            min_duration_sec = int(min_duration_sec) if min_duration_sec not in (None, "") else None
        except Exception:
            min_duration_sec = None
        
        if not url:
            return "URL required", 400

        cfg = load_config()
        allowed_channel_ids = (((cfg.get('settings') or {}).get('source') or {}).get('allowed_channel_ids') or [])
        try:
            allowed_channel_ids = [str(x).strip() for x in allowed_channel_ids if str(x).strip()]
        except Exception:
            allowed_channel_ids = []

        if min_duration_sec is not None and min_duration_sec > 0 or allowed_channel_ids:
            # Probe duration quickly via yt-dlp metadata (no download).
            try:
                p = subprocess.run(
                    [
                        'yt-dlp',
                        '--skip-download',
                        '--no-warnings',
                        '--dump-single-json',
                        str(url),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                if p.returncode != 0:
                    return jsonify({'error': 'duration_probe_failed', 'detail': (p.stderr or p.stdout or '').strip()}), 400

                raw = (p.stdout or '').strip()
                meta = None
                for line in raw.splitlines()[::-1]:
                    line = line.strip()
                    if line.startswith('{') and line.endswith('}'):
                        meta = json.loads(line)
                        break
                if meta is None:
                    meta = json.loads(raw)

                dur = meta.get('duration')
                if dur is None:
                    return jsonify({'error': 'duration_unknown'}), 400
                if min_duration_sec is not None and int(min_duration_sec) > 0 and int(dur) < int(min_duration_sec):
                    return jsonify({
                        'error': 'duration_too_short',
                        'duration_sec': int(dur),
                        'min_duration_sec': int(min_duration_sec),
                        'title': meta.get('title'),
                    }), 400

                if allowed_channel_ids:
                    ch = str(meta.get('channel_id') or '').strip()
                    if not ch:
                        return jsonify({'error': 'channel_unknown', 'title': meta.get('title')}), 400
                    if ch not in allowed_channel_ids:
                        return jsonify({'error': 'channel_not_allowed', 'channel_id': ch, 'title': meta.get('title')}), 400
            except FileNotFoundError:
                return jsonify({'error': 'yt_dlp_not_found'}), 500
            except Exception as e:
                return jsonify({'error': 'duration_probe_exception', 'detail': str(e)}), 400
        
        options = {
            "provider": provider,
            "source": "web_ui",
            "skip_subs": skip_subs,
            "niche": niche,
        }
        profile_str = str(profile).strip() if profile is not None else ""
        if profile_str and profile_str.lower() not in ("none", "null"):
            options["youtube_profile"] = profile_str

        # Add to queue/store and get consistent Job ID
        # Pass options so they are saved
        job_record = job_store.create_job(url, url, options=options)
        real_job_id = job_record['id']
        # The job is now queued. 'runner.py' (the independent worker) will pick it up.
        # Removed threading.Thread(target=run_wrapper...) to prevent Flask server from crashing
        # under heavy ML load and to enforce the V3.2 IPC model.
        
        return jsonify({'job_id': real_job_id, 'status': 'submitted'})
        
    except Exception as e:
        print(f"Submit Error: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/status')
def get_status():
    """Get current status including queue, running job, and history."""

    compact = str(request.args.get('compact', '')).lower() in ('1', 'true', 'yes')
    try:
        pending_limit = int(request.args.get('pending_limit') or 0)
    except Exception:
        pending_limit = 0
    try:
        queue_limit = int(request.args.get('queue_limit') or 0)
    except Exception:
        queue_limit = 0
    
    # 1. Parse Queue
    raw_queue = job_store.list_jobs()
    queue_data = []
    for line in raw_queue:
        if not line.strip() or line.strip().startswith('#'):
            continue
        parts = line.split('#', 1)
        url = parts[0].strip()
        opts = {}
        if len(parts) > 1:
            try:
                opts = json.loads(parts[1].strip())
            except json.JSONDecodeError:
                pass
        if compact:
            queue_data.append({"url": url})
        else:
            queue_data.append({"url": url, "options": opts})

    if queue_limit and queue_limit > 0:
        queue_data = queue_data[-queue_limit:]
    
    # 2. Get Running Jobs
    running = list(active_jobs.values())
    
    # 3. Get Pending Approval Jobs
    pending = []
    try:
        output_dir = JOBS_DIR
        if output_dir.exists():
            for job_dir in output_dir.iterdir():
                if job_dir.is_dir():
                    state_file = job_dir / "state.json"
                    if state_file.exists():
                        try:
                            state = json.loads(state_file.read_text("utf-8"))
                            if state.get("stages", {}).get("APPROVAL", {}).get("status") == "WAITING":
                                if compact:
                                    pending.append({
                                        "job_id": job_dir.name,
                                        "status": "WAITING_APPROVAL",
                                    })
                                else:
                                    pending.append({
                                        "job_id": job_dir.name,
                                        "status": "WAITING_APPROVAL",
                                        "stages": state.get("stages", {})
                                    })
                        except:
                            pass
    except Exception as e:
        print(f"Error scanning pending jobs: {e}")

    # 4. Get History
    history = []
    if not compact:
        history = load_history()

    if pending_limit and pending_limit > 0:
        pending = pending[:pending_limit]
    
    return jsonify({
        "running": running,
        "pending": pending,
        "queue": queue_data,
        "history": history
    })


@app.route('/api/status_compact')
def get_status_compact():
    """Lightweight status endpoint for automation.

    Returns only small, stable shapes to reduce token usage when polled frequently.
    """
    DEFAULT_PENDING_LIMIT = 50
    DEFAULT_QUEUE_LIMIT = 50
    try:
        pending_limit = int(request.args.get('pending_limit') or 0)
    except Exception:
        pending_limit = 0
    try:
        queue_limit = int(request.args.get('queue_limit') or 0)
    except Exception:
        queue_limit = 0

    # Treat 0 / missing as default (never unlimited)
    if pending_limit <= 0:
        pending_limit = DEFAULT_PENDING_LIMIT
    if queue_limit <= 0:
        queue_limit = DEFAULT_QUEUE_LIMIT
    if pending_limit > 500:
        pending_limit = 500
    if queue_limit > 500:
        queue_limit = 500

    # 1) Queue (read QUEUE_FILE directly so tests/monkeypatching work)
    from collections import deque
    q = deque(maxlen=queue_limit)
    try:
        if QUEUE_FILE.exists():
            with open(QUEUE_FILE, 'r', encoding='utf-8') as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith('#'):
                        continue
                    url = s.split('#', 1)[0].strip()
                    if url:
                        q.append({'url': url})
    except Exception:
        # Keep shape stable; best-effort behavior.
        q = deque(maxlen=queue_limit)

    queue_data = list(q)

    # 2) Pending approvals
    pending = []
    try:
        if JOBS_DIR.exists():
            # Deterministic order for stable slicing
            for job_dir in sorted(JOBS_DIR.iterdir(), key=lambda p: p.name):
                if not job_dir.is_dir():
                    continue
                state_file = job_dir / 'state.json'
                if not state_file.exists():
                    continue
                try:
                    state = json.loads(state_file.read_text(encoding='utf-8'))
                except Exception:
                    continue
                if state.get('stages', {}).get('APPROVAL', {}).get('status') == 'WAITING':
                    pending.append({'job_id': job_dir.name, 'status': 'WAITING_APPROVAL'})
                    if len(pending) >= pending_limit:
                        break
    except Exception:
        pending = []

    # pending already capped; keep as-is

    running_states = {"RUNNING", "STARTED", "INITIALIZING", "WAITING_APPROVAL", "CANCELLING"}
    running_count = 0
    try:
        for _job in active_jobs.values():
            st = str((_job or {}).get('status') or '').strip().upper()
            if st in running_states:
                running_count += 1
    except Exception:
        running_count = 0

    return jsonify({
        'pending': pending,
        'queue': queue_data,
        'running_count': int(running_count),
    })


@app.route('/api/queue', methods=['DELETE'])
def clear_queue():
    """Clear the job queue."""
    try:
        # 1. Clear queue.txt
        if QUEUE_FILE.exists():
            QUEUE_FILE.write_text("# Queue Inbox\n", encoding='utf-8')
            
        return jsonify({'success': True, 'message': 'Queue cleared'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/cancel/<job_id>', methods=['POST'])
def cancel_job(job_id):
    """Cancel a running or queued job."""
    print(f"🛑 Received CANCEL request for {job_id}")
    
    # 1. Check Running Jobs
    if job_id in active_jobs:
        job = active_jobs[job_id]
        if job['status'] in ['RUNNING', 'STARTED', 'Initializing', 'WAITING_APPROVAL']:
            # Signal Cancellation via File
            job_dir = JOBS_DIR / job_id
            if job_dir.exists():
                (job_dir / "STOP").touch()
                print(f"   Signal file created: {job_dir}/STOP")
            
            # Update State Immediately
            active_jobs[job_id]['status'] = 'CANCELLING'
            socketio.emit('worker_state', {'job_id': job_id, 'status': 'CANCELLING'})
            return jsonify({'status': 'cancelling', 'job_id': job_id})

    # 2. Check Queue (Manual Parse & Rewrite)
    try:
        if QUEUE_FILE.exists():
            lines = QUEUE_FILE.read_text(encoding='utf-8').splitlines()
            new_lines = []
            found = False
            for line in lines:
                if job_id in line: 
                    print(f"   Removing from queue: {line[:50]}...")
                    found = True
                    continue
                new_lines.append(line)
            
            if found:
                QUEUE_FILE.write_text("\n".join(new_lines), encoding='utf-8')
                return jsonify({'status': 'cancelled', 'msg': 'Removed from queue'})
                
    except Exception as e:
        print(f"Queue cancel error: {e}")
        return jsonify({'error': str(e)}), 500

    return jsonify({'error': 'Job not found'}), 404

@app.route('/api/queue/process', methods=['POST'])
def process_queue_trigger():
    """Manually trigger the background worker loop if stuck."""
    try:
        def worker_launcher():
            from runner import main
            # Mock args? Or import runner class
            # runner.py has main() which parses args.
            # Better to instantiate QueueManager and run loop?
            # Existing 'submit_job' spawns a single run_wrapper.
            # We want the DAEMON loop from runner.py
            
            # For now, let's just clear the queue as requested.
            pass
            
        return jsonify({'success': True, 'message': 'Worker triggered (Not Implemented yet)'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/jobs/<job_id>/approve', methods=['POST'])
def approve_job(job_id):
    """Approve a job that is waiting for approval."""
    try:
        from modules.utils import StateManager
        from modules.config import ConfigMerger
        from runner import run_job
        
        # 1. Load Config & State
        config = load_config()
        job_dir = JOBS_DIR / job_id
        
        if not job_dir.exists():
            return jsonify({'error': 'Job not found'}), 404
            
        state_mgr = StateManager(job_dir)
        state = state_mgr.load()
        
        if state['stages'].get('APPROVAL', {}).get('status') != "WAITING":
            return jsonify({'error': 'Job is not waiting for approval'}), 400
            
        # 2. Mark as APPROVED with Granular Selection
        data = request.get_json() or {}
        approved_clips = data.get('approved_clips') # List of clip indices (integers)
        
        # Merge with existing result (PRESERVE CLIPS!)
        existing_result = state['stages'].get('APPROVAL', {}).get('result', {})
        approval_data = existing_result.copy()
        approval_data.update({
            "manual_approval": True,
            "approved_at": time.time()
        })
        
        if approved_clips:
            approval_data["approved_list"] = approved_clips
            print(f"✅ User approved specific clips: {approved_clips}")
        else:
            print("✅ User approved ALL clips")
            
        state_mgr.update_stage("APPROVAL", "APPROVED", approval_data)
        
        # 3. Resume Job (Run in Thread)
        # job_record = job_store.get_job(job_id) # API might rely on ID, but state has it
        job_options = state.get('options', {})
        
        # Force merge provider if needed
        try:
            if job_options.get('provider'):
                 if 'settings' not in config: config['settings'] = {}
                 if 'moment_selection' not in config['settings']: config['settings']['moment_selection'] = {}
                 config['settings']['moment_selection']['provider'] = job_options.get('provider')
        except:
             pass

        def resume_wrapper():
            # Reset UI state to running
            if job_id not in active_jobs:
                active_jobs[job_id] = {'job_id': job_id, 'started_at': time.time()}
                
            active_jobs[job_id].update({
                'status': 'RUNNING',
                'stage': 'RESUMING'
            })
            socketio.emit('worker_state', active_jobs[job_id])
            
            # Callbacks
            def ui_callback(stage, percent):
                if job_id in active_jobs:
                    active_jobs[job_id].update({'stage': stage, 'progress': percent, 'status': 'RUNNING'})
                socketio.emit('worker_progress', {'job_id': job_id, 'stage': stage, 'progress': percent})
            
            def log_callback(log_entry):
                socketio.emit('log', log_entry)

            # RUN
            print(f"▶️ Resuming Job {job_id} after approval...")
            success = run_job(None, job_id, config, status_callback=ui_callback, log_callback=log_callback)
            
            # Finalize
            # Finalize
            final_status = 'COMPLETED' if success else 'FAILED'
            if job_id in active_jobs:
                active_jobs[job_id]['status'] = final_status
                if success: active_jobs[job_id]['progress'] = 100
                socketio.emit('worker_state', active_jobs[job_id])
                
                # Cleanup
                if final_status == 'COMPLETED':
                     # Keep for a bit or delete? history has it.
                     pass 
                # If we want to clear from active list logic:
                # del active_jobs[job_id]

        threading.Thread(target=resume_wrapper, daemon=True).start()
        
        return jsonify({'success': True, 'status': 'RESUMING'})

    except Exception as e:
        print(f"Approve Error: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/jobs/<job_id>/clips', methods=['GET'])
def get_job_clips(job_id):
    """Get clips for a specific job."""
    try:
        from modules.utils import StateManager
        config = load_config()
        job_dir = JOBS_DIR / job_id
        
        if not job_dir.exists():
            return jsonify({'error': 'Job not found'}), 404
            
        state_mgr = StateManager(job_dir)
        state = state_mgr.load()
        
        # Try to get clips from APPROVAL stage first, then RENDER
        clips = state.get('stages', {}).get('APPROVAL', {}).get('result', {}).get('clips', [])
        if not clips:
            clips = state.get('stages', {}).get('RENDER', {}).get('result', {}).get('clips', [])
            
        return jsonify({'clips': clips})
    except Exception as e:
         return jsonify({'error': str(e)}), 500

@app.route('/api/jobs/<job_id>/reject', methods=['POST'])
def reject_job(job_id):
    """Reject a job."""
    try:
        from modules.utils import StateManager
        config = load_config()
        job_dir = JOBS_DIR / job_id
        
        if job_dir.exists():
            state_mgr = StateManager(job_dir)
            state_mgr.update_stage("APPROVAL", "REJECTED", {"rejected_at": time.time()})
            
        return jsonify({'success': True, 'status': 'REJECTED'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/files/<job_id>/<filename>')
def get_job_file(job_id, filename):
    """Serve a file from a job directory."""
    try:
        # Use global JOBS_DIR which is absolute and correct
        job_dir = JOBS_DIR / job_id
        file_path = job_dir / filename
        
        print(f"[FILE DEBUG] Request: job_id={job_id}, filename={filename}")
        print(f"[FILE DEBUG] Resolved job_dir: {job_dir}")
        print(f"[FILE DEBUG] job_dir exists: {job_dir.exists()}")
        print(f"[FILE DEBUG] Target file: {file_path}")
        print(f"[FILE DEBUG] Target file exists: {file_path.exists()}")
        
        if not job_dir.exists():
            print(f"[FILE DEBUG] ERROR: Job dir not found")
            return jsonify({'error': 'Job not found'}), 404
            
        if not file_path.exists():
             print(f"[FILE DEBUG] ERROR: File not found")
             # return jsonify({'error': 'File not found'}), 404 # Let send_from_directory handle/verify too
             
        return send_from_directory(job_dir, filename)
    except Exception as e:
        print(f"[FILE DEBUG] EXCEPTION: {e}")
        return jsonify({'error': str(e)}), 404



@app.route('/api/history')
def get_history():
    """Get job history."""
    compact = str(request.args.get('compact', '')).lower() in ('1', 'true', 'yes')
    try:
        limit = int(request.args.get('limit') or 20)
    except Exception:
        limit = 20
    if limit < 1:
        limit = 20
    if limit > 200:
        limit = 200

    history = load_history(limit=limit)
    if compact:
        # Only return fields needed for dedupe
        compact_items = []
        for h in history:
            if not isinstance(h, dict):
                continue
            compact_items.append({
                'job_id': h.get('job_id'),
                'url': h.get('url'),
                'status': h.get('status'),
                'timestamp': h.get('timestamp'),
            })
        history = compact_items

    return jsonify({"history": history})


@app.route('/api/history_compact')
def get_history_compact():
    """Return recently processed source URLs for dedupe."""
    try:
        limit = int(request.args.get('limit') or 200)
    except Exception:
        limit = 200
    if limit < 1:
        limit = 1
    if limit > 1000:
        limit = 1000

    urls = []
    for h in load_history(limit=limit):
        if isinstance(h, dict) and h.get('url'):
            urls.append(h.get('url'))

    return jsonify({'urls': urls})

def load_history(limit: int = 20):
    """Load history from file."""
    if not HISTORY_FILE.exists():
        return []
    
    history = []
    try:
        lines = HISTORY_FILE.read_text(encoding='utf-8').splitlines()
        for line in lines:
            if not line.strip() or line.strip().startswith('#'):
                continue
            try:
                entry = json.loads(line)
                history.append(entry)
            except json.JSONDecodeError:
                continue
        
        # Return most recent first
        history.reverse()
        return history[:limit]
    except Exception:
        return []

@app.route('/api/settings', methods=['GET'])
def get_settings():
    """Get current configuration."""
    try:
        config = load_config()
        return jsonify(config)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/settings', methods=['POST'])
def update_settings():
    """Update configuration."""
    try:
        new_settings = request.json
        if not new_settings:
            return jsonify({'error': 'No data provided'}), 400
        
        current_config = load_config()
        
        def deep_update(d, u):
            for k, v in u.items():
                if isinstance(v, dict):
                    d[k] = deep_update(d.get(k, {}), v)
                else:
                    d[k] = v
            return d
            
        updated_config = deep_update(current_config, new_settings)
        
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            yaml.dump(updated_config, f, default_flow_style=False, sort_keys=False)
            
        return jsonify({'status': 'updated', 'config': updated_config})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/logs/<job_id>')
def get_job_logs(job_id):
    """Get logs for a specific job."""
    try:
        job_dir = JOBS_DIR / job_id
        log_file = job_dir / 'job.log'
        
        if not log_file.exists():
            return jsonify({'error': 'Log file not found'}), 404
        
        # Read log content
        log_content = log_file.read_text(encoding='utf-8')
        
        return jsonify({
            'job_id': job_id,
            'log_content': log_content,
            'log_path': str(log_file)
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/settings/upload-client-secret', methods=['POST'])
def upload_client_secret():
    """Upload the 'client_secret.json' file needed for OAuth."""
    try:
        if 'file' not in request.files:
            return jsonify({'error': 'No file part'}), 400
        
        file = request.files['file']
        if not file:
            return jsonify({'error': 'No file selected'}), 400
            
        if not file.filename.endswith('.json'):
            return jsonify({'error': 'File must be a JSON file'}), 400
            
        # Save as config/client_secret.json
        target_path = root_dir / "config" / "client_secret.json"
        
        content = file.read().decode('utf-8')
        try:
            json.loads(content)
        except json.JSONDecodeError:
            return jsonify({'error': 'Invalid JSON'}), 400
            
        target_path.write_text(content, encoding='utf-8')
        
        # Update config to point to it (if not already)
        current_config = load_config()
        if 'youtube' not in current_config:
            current_config['youtube'] = {}
            
        current_config['youtube']['client_secret_path'] = "config/client_secret.json"
        
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            yaml.dump(current_config, f, default_flow_style=False, sort_keys=False)
            
        return jsonify({'status': 'uploaded'})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/settings/upload-profile-secret', methods=['POST'])
def upload_profile_secret():
    """Upload a Client Secret specific to a profile."""
    try:
        if 'file' not in request.files:
            return jsonify({'error': 'No file uploaded'}), 400
        
        file = request.files['file']
        if not file.filename.endswith('.json'):
            return jsonify({'error': 'File must be a JSON file'}), 400
            
        # Generate safe filename
        import uuid
        safe_name = f"client_secret_profile_{uuid.uuid4().hex[:8]}.json"
        target_path = root_dir / "config" / safe_name
        
        content = file.read().decode('utf-8')
        try:
            data = json.loads(content)
            if 'installed' not in data and 'web' not in data:
                 return jsonify({'error': 'Invalid Client Secret file. Must contain "installed" or "web".'}), 400
        except json.JSONDecodeError:
            return jsonify({'error': 'Invalid JSON'}), 400
            
        target_path.write_text(content, encoding='utf-8')
        
        return jsonify({'success': True, 'path': f"config/{safe_name}"})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/settings/connect-profile', methods=['POST'])
def connect_profile():
    """Trigger the browser-based OAuth flow for a profile."""
    try:
        from modules.youtube_uploader import YouTubeUploader
        
        data = request.json
        profile = data.get('profile')
        custom_secret = data.get('custom_secret_path') # Optional path relative to root
        
        if not profile:
            return jsonify({'error': 'Profile name required'}), 400
            
        # Add to config first if not exists (so Uploader finds the path)
        current_config = load_config()
        if 'youtube' not in current_config:
            current_config['youtube'] = {}
        if 'profiles' not in current_config['youtube']:
            current_config['youtube']['profiles'] = {}
            
        # Define target path for credentials
        safe_name = "".join(c for c in profile if c.isalnum() or c in ('_','-'))
        cred_filename = f"youtube_credentials_{safe_name}.json"
        
        # We temporarily save this mapping so Uploader knows where to write
        if custom_secret:
             # Store as dict
             current_config['youtube']['profiles'][profile] = {
                 'token': f"config/{cred_filename}",
                 'secret': custom_secret
             }
        else:
             # Store as string (legacy/default)
             current_config['youtube']['profiles'][profile] = f"config/{cred_filename}"
        
        # Instantiate
        uploader = YouTubeUploader(current_config, profile=profile)
        
        if not uploader.is_configured():
            return jsonify({'error': 'Client Secret not found. Please upload client_secret.json first.'}), 400
            
        # Non-blocking auth? 
        # Flask is single threaded by default unless threaded=True or uwsgi/gunicorn
        # In this dev setup, we can probably block for a bit, or launch thread?
        # Ideally, we launch a thread to open browser BUT we need to save the result.
        # Flow.run_local_server() blocks.
        # If we block here, the frontend waits. That is actually fine for "Connecting...".
        
        # Async Auth to prevent blocking UI
        import threading
        
        def run_auth_thread():
            try:
                # Reload uploader inside thread to be safe
                # (Or just use the instance we created)
                success = uploader.authenticate()
                if success:
                    # Persist config (Must re-load config to avoid race conditions?)
                    # For simplicity, we just save the current_config we have, 
                    # assuming no other writes happen concurrently.
                    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
                        yaml.dump(current_config, f, default_flow_style=False, sort_keys=False)
                    print(f"✅ [Thread] Profile '{profile}' connected successfully.")
                else:
                    print(f"❌ [Thread] Auth failed for '{profile}'")
            except Exception as e:
                print(f"❌ [Thread] Auth Error: {e}")

        # Start thread
        thread = threading.Thread(target=run_auth_thread)
        thread.daemon = True
        thread.start()
        
        return jsonify({
            'success': True, 
            'status': 'auth_started', 
            'message': 'Authentication started. Please check the backend console or browser popup.'
        })
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/settings/import-profile', methods=['POST'])
def import_profile():
    """Import a credentials JSON file for a new profile."""
    try:
        if 'file' not in request.files:
            return jsonify({'error': 'No file part'}), 400
        
        file = request.files['file']
        profile_name = request.form.get('name')
        
        if not file or not profile_name:
            return jsonify({'error': 'File and profile name required'}), 400
            
        if not file.filename.endswith('.json'):
            return jsonify({'error': 'File must be a JSON file'}), 400
        
        # Save to config dir
        safe_name = "".join(c for c in profile_name if c.isalnum() or c in ('_','-'))
        target_filename = f"youtube_credentials_{safe_name}.json"
        target_path = root_dir / "config" / target_filename
        
        # Save content
        content = file.read().decode('utf-8')
        # Validate JSON
        try:
            data = json.loads(content)
            
            # Check if this is accidentally a client_secret file
            if 'installed' in data or 'web' in data:
                 return jsonify({'error': 'This looks like a Client Secret. Please upload a Token file (containing refresh_token) or use "Connect Account".'}), 400
                 
            # Check for minimal credential fields (except for legacy/simple formats, but typically we need token)
            # if 'token' not in data and 'refresh_token' not in data:
            #     return jsonify({'error': 'Invalid Token file. Missing "token" or "refresh_token".'}), 400
                 
        except json.JSONDecodeError:
            return jsonify({'error': 'Invalid JSON content'}), 400
            
        target_path.write_text(content, encoding='utf-8')
        
        # Update app_config.yaml
        current_config = load_config()
        
        # Ensure structure exists
        if 'youtube' not in current_config:
            current_config['youtube'] = {}
        if 'profiles' not in current_config['youtube']:
            current_config['youtube']['profiles'] = {}
            
        # Add new profile mapping (relative path)
        current_config['youtube']['profiles'][profile_name] = f"config/{target_filename}"
        
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            yaml.dump(current_config, f, default_flow_style=False, sort_keys=False)
            
        return jsonify({'status': 'imported', 'profile': profile_name, 'path': str(target_path)})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/settings/verify-profile', methods=['POST'])
def verify_profile():
    """Verify a YouTube profile's credentials."""
    try:
        from modules.youtube_uploader import YouTubeUploader
        
        data = request.json
        profile_name = data.get('profile')
        
        if not profile_name:
            return jsonify({'error': 'Profile name required'}), 400
            
        current_config = load_config()
        
        # Instantiate and test
        uploader = YouTubeUploader(current_config, profile=profile_name)
        result = uploader.verify_channel()
        
        if result['success']:
            return jsonify(result)
        else:
            return jsonify(result), 400
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/settings/delete-profile', methods=['POST'])
def delete_profile():
    """Delete a YouTube profile and its credentials file."""
    try:
        data = request.json
        profile_name = data.get('profile')
        
        if not profile_name:
            return jsonify({'error': 'Profile name required'}), 400
            
        current_config = load_config()
        
        if 'youtube' in current_config and 'profiles' in current_config['youtube']:
            if profile_name in current_config['youtube']['profiles']:
                # Get profile data (could be dict or string)
                profile_data = current_config['youtube']['profiles'][profile_name]
                
                # Collect file paths to delete
                files_to_delete = []
                if isinstance(profile_data, dict):
                    if 'token' in profile_data:
                        files_to_delete.append(root_dir / profile_data['token'])
                    if 'secret' in profile_data:
                        files_to_delete.append(root_dir / profile_data['secret'])
                elif isinstance(profile_data, str):
                    files_to_delete.append(root_dir / profile_data)
                
                # Remove from config
                del current_config['youtube']['profiles'][profile_name]
                
                # If deleted profile was active, reset to first remaining or "default"
                if current_config['youtube'].get('active_profile') == profile_name:
                    remaining = list(current_config['youtube'].get('profiles', {}).keys())
                    current_config['youtube']['active_profile'] = remaining[0] if remaining else 'default'
                
                # Save config
                with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
                    yaml.dump(current_config, f, default_flow_style=False, sort_keys=False)
                
                # Delete credential files
                for full_path in files_to_delete:
                    if full_path.exists():
                        try:
                            full_path.unlink()
                            print(f"Deleted: {full_path}")
                        except Exception as e:
                            print(f"Warning: Could not delete file {full_path}: {e}")
                        
                return jsonify({'success': True})
        
        return jsonify({'error': 'Profile not found'}), 404
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500



def find_free_port():
    """Find a free port to use."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('', 0))
        s.listen(1)
        port = s.getsockname()[1]
    return port

def open_browser(port):
    """Open browser after short delay."""
    time.sleep(1.5)
    webbrowser.open(f'http://localhost:{port}')

def poll_active_jobs():
    """
    Background thread to poll job states from disk.
    This bridges the gap between the independent runner daemon and the dashboard.
    """
    while True:
        try:
            # list all job directories
            if not JOBS_DIR.exists():
                time.sleep(2)
                continue
                
            for job_dir in JOBS_DIR.iterdir():
                if not job_dir.is_dir() or not job_dir.name.startswith("job_"):
                    continue
                
                job_id = job_dir.name
                state_file = job_dir / "state.json"
                
                # Skip if no state file
                if not state_file.exists():
                    continue

                # Read state safely
                try:
                    state = json.loads(state_file.read_text(encoding='utf-8'))
                except:
                    continue
                    
                status = state.get("status", "PENDING")
                stages = state.get("stages", {})
                
                # Check for ZOMBIE/STALE jobs
                # If status is RUNNING but state file hasn't been updated in 2 hours, mark as FAILED
                try:
                    last_update = state_file.stat().st_mtime
                    if status not in ["COMPLETED", "FAILED", "CANCELLED"] and (time.time() - last_update > 7200):
                        print(f"💀 Found ZOMBIE Job {job_id}. Marking as FAILED.")
                        state['status'] = "FAILED"
                        state['error'] = "Job expired (Zombie/Stale) - Server Restarted?"
                        status = "FAILED"
                        with open(state_file, 'w', encoding='utf-8') as f:
                            json.dump(state, f)
                except Exception as e:
                    print(f"Error checking zombie state: {e}")

                # Determine progress/stage
                current_stage = "INITIALIZING"
                progress = 0
                
                # Rough progress mapping
                if status == "COMPLETED":
                    progress = 100
                    current_stage = "DONE"
                elif status == "FAILED":
                    progress = 0
                    current_stage = "FAILED"
                else:
                    # Map stages to progress
                    if "render" in stages or stages.get("RENDER", {}).get("status") == "DONE":
                        progress = 90
                        current_stage = "Rendering"
                    elif "subtitle" in stages or stages.get("SUBTITLE", {}).get("status") == "DONE":
                        progress = 80
                        current_stage = "Generating Subtitles"
                    elif "transcribe" in stages or stages.get("TRANSCRIBE", {}).get("status") == "DONE":
                        progress = 60
                        current_stage = "Transcribing"
                    elif "download" in stages or stages.get("DOWNLOAD", {}).get("status") == "DONE":
                        progress = 20
                        current_stage = "Processing Video"
                    else:
                        progress = 5
                        current_stage = "Starting"

                # Update Active Jobs Memory
                # This ensures new jobs from daemon appear
                if job_id not in active_jobs:
                    active_jobs[job_id] = {
                        'job_id': job_id,
                        'url': 'Loading...', # Will needed to read from args/config if possible
                        'started_at': time.time()
                    }
                
                # Only emit if changed? For now emit periodically is safer for sync
                # But to save bandwidth, maybe checks?
                # Let's just emit 'worker_state' and let frontend handle dedup
                
                # Check if we need to emit
                last_known = active_jobs[job_id]
                if last_known.get('status') != status or last_known.get('stage') != current_stage:
                     socketio.emit('worker_state', {
                        'job_id': job_id,
                        'status': status,
                        'stage': current_stage,
                        'progress': progress
                     })
                     
                     socketio.emit('job_progress', {
                        'job_id': job_id,
                        'progress': progress,
                        'stage': current_stage
                     })
                     
                     # Update memory
                     if status in ['FAILED', 'COMPLETED', 'CANCELLED', 'TIMEOUT']:
                         active_jobs.pop(job_id, None)
                     else:
                         active_jobs[job_id].update({
                            'status': status,
                            'stage': current_stage,
                            'progress': progress
                         })

        except Exception as e:
            print(f"Polling Error: {e}")
            
        time.sleep(2)


def supervise_youtube_autotrigger(config):
    auto_cfg = ((config.get('settings') or {}).get('youtube_autotrigger') or {}) if isinstance(config, dict) else {}
    if not bool(auto_cfg.get('auto_start_on_dashboard', True)):
        return
    interval_sec = max(30, int(auto_cfg.get('supervisor_interval_sec') or 60))
    initial_delay_sec = max(5, int(auto_cfg.get('supervisor_initial_delay_sec') or 90))
    time.sleep(initial_delay_sec)
    while True:
        try:
            ensure_autotrigger_running(root_dir)
        except Exception as e:
            print(f"[youtube-autotrigger-supervisor] {e}")
        time.sleep(interval_sec)

# ============ Main ============
if __name__ == '__main__':
    config = load_config()
    
    # Initialize Bot Manager
    tg_conf = config.get('telegram', {})
    if tg_conf.get('enabled') and tg_conf.get('bot_token'):
        try:
            bot_token = tg_conf.get('bot_token')
            chat_id = tg_conf.get('chat_id')
            
            # Sanity check variables (substitution happening in load_config now)
            # Telegram Bot is now run as a SEPARATE SERVICE (modules/telegram_service.py)
            # This prevents conflict and ensures stability.
            pass
            # if bot_token and ":" in bot_token:
            #     bot_manager = BotManager(bot_token, chat_id, job_store, queue_manager, submit_job_via_bot)
            #     print("!!! DEBUG: Starting Bot Manager form app.py !!!")
            #     bot_manager.set_system_stats_callback(get_system_stats)
            #     bot_manager.start()
            # else:
            #     print("⚠️ Telegram Token Invalid. Bot disabled.")
        except Exception as e:
             print(f"⚠️ Failed to start Telegram Bot: {e}")

    
    # Use config port, or find a free one
    port = config.get('settings', {}).get('flask_port', 0)
    if port == 0:
        port = find_free_port()
    
    # Save port to a file so runner can find it
    port_file = root_dir / 'runtime' / 'dashboard_port.txt'
    port_file.parent.mkdir(parents=True, exist_ok=True)
    port_file.write_text(str(port))
    
    print(f"""
╔══════════════════════════════════════════╗
║     🎬 BMAD Dashboard v3.1               ║
║     Running on http://localhost:{port}      ║
╚══════════════════════════════════════════╝
    """)
    
    # Auto-open browser
    threading.Thread(target=open_browser, args=(port,), daemon=True).start()
    
    # Start Polling Thread
    threading.Thread(target=poll_active_jobs, daemon=True).start()
    threading.Thread(target=supervise_youtube_autotrigger, args=(config,), daemon=True).start()
    
    socketio.run(app, host='0.0.0.0', port=port, debug=False, allow_unsafe_werkzeug=True)
