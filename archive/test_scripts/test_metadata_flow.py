"""
Test metadata extraction and archiving flow.
This simulates what app.py does when archiving a job.
"""
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from modules.utils import StateManager
from modules.queue_manager import QueueManager
import json

# Test with job_1769519204 (latest job)
job_id = "job_1769519204"
url = "https://www.youtube.com/watch?v=9xo4pOaTsxY"
options = {"provider": "groq", "source": "web_ui"}

# Initialize
runtime_dir = Path("runtime")
queue_mgr = QueueManager(runtime_dir)

# Extract metadata (same logic as app.py)
metadata = {}
job_dir_path = runtime_dir / "jobs" / job_id

print(f"[TEST] Job dir: {job_dir_path}")
print(f"[TEST] Job dir exists: {job_dir_path.exists()}")

if job_dir_path.exists():
    state_mgr = StateManager(job_dir_path)
    state = state_mgr.load()
    
    print(f"[TEST] State loaded")
    
    download_stage = state.get('stages', {}).get('DOWNLOAD', {})
    download_result = download_stage.get('result', {})
    
    print(f"[TEST] Download result: {download_result}")
    
    metadata['title'] = download_result.get('title', 'Unknown')
    metadata['channel'] = download_result.get('uploader', download_result.get('channel', 'Unknown'))
    
    log_file = job_dir_path / 'job.log'
    if log_file.exists():
        metadata['log_path'] = str(log_file)
    
    print(f"[TEST] Final metadata: {metadata}")

# Now test archive_job
print(f"\n[TEST] Testing archive_job with metadata: {metadata}")

# Read queue_manager.py to verify the fix
queue_mgr_code = Path("modules/queue_manager.py").read_text()
if "if metadata is not None:" in queue_mgr_code:
    print("[TEST] ✅ queue_manager.py has correct fix (if metadata is not None)")
else:
    print("[TEST] ❌ queue_manager.py STILL HAS OLD CODE (if metadata:)")

# Call archive_job
queue_mgr.archive_job(url, options, "COMPLETED", job_id, metadata)

print(f"\n[TEST] Archive complete. Check last line of history.txt:")
history_file = runtime_dir / "history.txt"
lines = history_file.read_text(encoding='utf-8').splitlines()
last_entry = json.loads(lines[-1]) if lines else {}

print(f"[TEST] Last history entry:")
print(json.dumps(last_entry, indent=2))

if 'title' in last_entry:
    print("[TEST] ✅✅✅ METADATA SAVED SUCCESSFULLY!")
else:
    print("[TEST] ❌❌❌ METADATA MISSING!")
