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

# Configure Flask to use absolute path for static
static_folder = root_dir / "ui" / "static"
app = Flask(__name__, static_folder=str(static_folder), static_url_path='')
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
            "youtube_profile": None,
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


@app.route('/hello_debug')
def hello_debug():
    return "HELLO_DEBUG_CONFIRMED"

@app.route('/')
def index():
    """Serve the React dashboard."""
    try:
        return app.send_static_file('index.html')
    except Exception as e:
        app.logger.error(f"Failed to serve index.html: {e}")
        return f"Internal Server Error: {e}", 500

def run_wrapper(url_arg=None, provider_arg=None, profile_arg=None, skip_subs_arg=False, preset_job_id=None, telegram_chat_id=None):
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
        
        # Callback to update UI
        def ui_callback(stage, percent):
            # Update local state so /api/status works
            if real_job_id not in active_jobs:
                active_jobs[real_job_id] = {'job_id': real_job_id, 'url': url, 'started_at': time.time()}
                
            active_jobs[real_job_id].update({
                'stage': stage,
                'progress': percent,
                'status': 'RUNNING'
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
            
        success = run_job(url, real_job_id, job_config, status_callback=ui_callback, log_callback=log_callback)
        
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
        provider = data.get('provider', 'groq')
        profile = data.get('youtube_profile')
        skip_subs = data.get('skip_subs', False)
        
        if not url:
            return "URL required", 400
        
        options = {
            "provider": provider, 
            "source": "web_ui",
            "youtube_profile": profile,
            "skip_subs": skip_subs
        }

        # Add to queue/store and get consistent Job ID
        # Pass options so they are saved
        job_record = job_store.create_job(url, url, options=options)
        real_job_id = job_record['id']
        
        # Start Thread with explicit args
        threading.Thread(target=run_wrapper, args=(url, provider, profile, skip_subs, real_job_id, None), daemon=True).start()
        
        return jsonify({'job_id': real_job_id, 'status': 'submitted'})
        
    except Exception as e:
        print(f"Submit Error: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/status')
def get_status():
    """Get current status including queue, running job, and history."""
    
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
        queue_data.append({"url": url, "options": opts})
    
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
    history = load_history()
    
    return jsonify({
        "running": running,
        "pending": pending,
        "queue": queue_data,
        "history": history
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
    history = load_history()
    return jsonify({"history": history})

def load_history():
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
        
        # Return most recent first, limit to 20
        history.reverse()
        return history[:20]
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
                # Get file path
                rel_path = current_config['youtube']['profiles'][profile_name]
                full_path = root_dir / rel_path
                
                # Remove from config
                del current_config['youtube']['profiles'][profile_name]
                
                # Save config
                with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
                    yaml.dump(current_config, f, default_flow_style=False, sort_keys=False)
                
                # Delete file
                if full_path.exists():
                    try:
                        full_path.unlink()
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
    
    socketio.run(app, host='0.0.0.0', port=port, debug=False, allow_unsafe_werkzeug=True)
