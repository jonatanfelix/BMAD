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
        
    return jsonify({
        "queue_count": len(queue),
        "queue": queue,
        "history": history
    })

if __name__ == '__main__':
    config = load_config()
    port = config.get('settings', {}).get('flask_port', 5000)
    # Allow port override from env if needed, but config is primary source per v3.1
    app.run(host='0.0.0.0', port=port, debug=True)
