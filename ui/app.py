from flask import Flask, render_template, request, jsonify
from pathlib import Path
import yaml
import sys

# Add project root to path for module imports
root_dir = Path(__file__).parent.parent
sys.path.append(str(root_dir))

from ui.jobstore import JobStore

app = Flask(__name__)

# Configuration
CONFIG_PATH = root_dir / "config" / "app_config.yaml"
QUEUE_FILE = root_dir / "runtime" / "queue.txt"
HISTORY_FILE = root_dir / "runtime" / "history.txt"
JOBS_DIR = root_dir / "runtime" / "jobs"

def load_config():
    if not CONFIG_PATH.exists():
        return {}
    return yaml.safe_load(CONFIG_PATH.read_text(encoding='utf-8'))

# Initialize JobStore
job_store = JobStore(str(QUEUE_FILE))

@app.route('/')
def index():
    """Render the job submission form."""
    return render_template('job_form.html')

@app.route('/submit', methods=['POST'])
def submit_job():
    """Handle job submission."""
    try:
        url = request.form.get('url')
        provider = request.form.get('provider')
        
        if not url:
            return "URL is required", 400
            
        # Create options dict
        options = {
            "provider": provider,
            "source": "web_ui"
        }
        
        # Add to queue
        job_store.create_job(url, options)
        
        return f"""
        <div class="alert alert-success" role="alert">
            <h4 class="alert-heading">Job Queued! 🚀</h4>
            <p>Video: {url}</p>
            <p>Provider: {provider}</p>
            <hr>
            <p class="mb-0"><a href="/" class="alert-link">Submit another video</a></p>
        </div>
        """
        
    except Exception as e:
        return f"""
        <div class="alert alert-danger" role="alert">
            <h4 class="alert-heading">Error ❌</h4>
            <p>{str(e)}</p>
            <hr>
            <p class="mb-0"><a href="/" class="alert-link">Try again</a></p>
        </div>
        """, 500

@app.route('/api/status')
def get_status():
    """Return queue and history status."""
    import json
    
    # 1. Parse Queue
    queue = []
    if QUEUE_FILE.exists():
        lines = QUEUE_FILE.read_text(encoding='utf-8').splitlines()
        for line in lines:
            line = line.strip()
            if line and not line.startswith('#'):
                parts = line.split('#', 1)
                queue.append({
                    "url": parts[0].strip(),
                    "options": json.loads(parts[1].strip()) if len(parts) > 1 else {}
                })
                
    # 2. Parse History (Last 10)
    history = []
    if HISTORY_FILE.exists():
        lines = HISTORY_FILE.read_text(encoding='utf-8').splitlines()
        for line in lines:
            if line.strip() and not line.startswith('#'):
                try:
                    history.append(json.loads(line))
                except: pass
        history = history[-10:][::-1] # Last 10, reversed
        
    # 3. Detect Running Jobs
    # Logic: Folder exists in runtime/jobs BUT not in history list IDs
    running = []
    processed_ids = {h.get('job_id') for h in history} # Note: history only has last 10. 
    # Better: Read all history IDs? 
    # For now, let's assume if it's not in last 10, it effectively might be old or running.
    # Actually, we should check distinct job IDs.
    # Safe check: if folder mod time is recent (< 1 hour)? 
    # Or just check if folder exists and not in FULL history.
    
    # Read full history IDs for exclusion
    all_history_ids = set()
    if HISTORY_FILE.exists():
        lines = HISTORY_FILE.read_text(encoding='utf-8').splitlines()
        for line in lines:
            try:
                entry = json.loads(line)
                if 'job_id' in entry: all_history_ids.add(entry['job_id'])
            except: pass

    if JOBS_DIR.exists():
        for job_dir in JOBS_DIR.iterdir():
            if job_dir.is_dir() and job_dir.name.startswith("job_"):
                if job_dir.name not in all_history_ids:
                    # Parse job.log for progress
                    url = "Unknown"
                    progress = "Initializing..."
                    log_file = job_dir / "job.log"
                    if log_file.exists():
                        try:
                            log_text = log_file.read_text(encoding='utf-8', errors='ignore')
                            lines = [l.strip() for l in log_text.splitlines() if l.strip()]
                            
                            # 1. Finds URL
                            for line in lines:
                                if "Starting Job" in line and "http" in line:
                                    # Extract URL safely
                                    parts = line.split("http", 1)
                                    if len(parts) > 1:
                                        url = "http" + parts[1].strip()
                                    break
                            
                            # 2. Find latest Status (Scan last 10 lines for most relevant)
                            progress = "Initializing..."
                            if lines:
                                # Look for progress lines first (reversed)
                                found_best = False
                                relevant_lines = lines[-10:] # Look at last 10
                                
                                # Priority 1: Download Progress (Contains %)
                                for l in reversed(relevant_lines):
                                    if "%" in l and "Downloading" in l:
                                        # Clean it up: Remove "INFO - " prefix if present
                                        parts = l.split(" - ")
                                        progress = parts[-1] if len(parts) >= 4 else l
                                        found_best = True
                                        break
                                
                                # Priority 2: Stage Updates (e.g. "Starting...", "Transcribing...")
                                if not found_best:
                                    for l in reversed(relevant_lines):
                                        # meaningful keywords
                                        if any(k in l for k in ["Starting Job", "Transcribing", "Rendering", "Analyzing", "Completed"]):
                                            parts = l.split(" - ")
                                            progress = parts[-1] if len(parts) >= 4 else l
                                            found_best = True
                                            break
                                
                                # Fallback: Just the last line, but clean it
                                if not found_best:
                                    last_line = lines[-1]
                                    parts = last_line.split(" - ")
                                    raw_msg = parts[-1] if len(parts) >= 4 else last_line
                                    # Truncate if too long (backend side safety)
                                    progress = (raw_msg[:75] + '...') if len(raw_msg) > 75 else raw_msg
                        except: 
                            progress = "Error reading log"
                    
                    running.append({
                        "job_id": job_dir.name,
                        "url": url,
                        "status": "RUNNING",
                        "progress": progress
                    })
    
    # 3.1 Filter out stale jobs (Zombies from crashes)
    # If no updates for > 10 minutes, don't show as running
    import time
    current_time = time.time()
    active_running = []
    
    for job in running:
        job_path = JOBS_DIR / job['job_id']
        # Check job.log mtime if exists, else folder mtime
        log_p = job_path / "job.log"
        last_mtime = log_p.stat().st_mtime if log_p.exists() else job_path.stat().st_mtime
        
        # 10 minutes timeout (600s)
        if (current_time - last_mtime) < 600:
            active_running.append(job)
        # else: It's silent/zombie, so we hide it (User requested "Hilang")

    # Build response with cache-busting headers
    response = jsonify({
        "queue_count": len(queue),
        "queue": queue,
        "running": active_running,
        "history": history
    })
    
    # CRITICAL: No-cache headers prevent browser from serving stale status
    # Inspired by: BMAD-Dashboard-Fix.md - Cache-busting best practice
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    
    return response

if __name__ == '__main__':
    config = load_config()
    port = config.get('settings', {}).get('flask_port', 5000)
    # Allow port override from env if needed, but config is primary source per v3.1
    app.run(host='0.0.0.0', port=port, debug=True)
