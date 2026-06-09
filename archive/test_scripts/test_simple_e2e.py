"""
SIMPLE END-TO-END TEST (No external dependencies)
Tests metadata fix by submitting job via API and checking history.
"""
import sys
import time
import json
from pathlib import Path
import urllib.request
import urllib.error
import os
import signal

PROJECT_ROOT = Path(__file__).parent
HISTORY_FILE = PROJECT_ROOT / "runtime" / "history.txt"
SERVER_URL = "http://localhost:7777"

def check_server():
    """Check if server is running."""
    try:
        req = urllib.request.Request(f"{SERVER_URL}/api/status")
        with urllib.request.urlopen(req, timeout=2) as response:
            return response.status == 200
    except:
        return False

def submit_job(url):
    """Submit job via API."""
    print(f"[TEST] Submitting job: {url}")
    
    data = json.dumps({
        "url": url,
        "provider": "groq",
        "youtube_profile": "default"
    }).encode('utf-8')
    
    req = urllib.request.Request(
        f"{SERVER_URL}/submit",
        data=data,
        headers={'Content-Type': 'application/json'}
    )
    
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            result = json.loads(response.read().decode('utf-8'))
            print(f"[TEST] ✅ Job submitted: {result.get('job_id')}")
            return result.get('job_id')
    except Exception as e:
        print(f"[TEST] ❌ Submit failed: {e}")
        return None

def get_status():
    """Get current status."""
    try:
        req = urllib.request.Request(f"{SERVER_URL}/api/status")
        with urllib.request.urlopen(req, timeout=2) as response:
            return json.loads(response.read().decode('utf-8'))
    except:
        return None

def wait_for_completion(timeout=180):
    """Wait for job to complete."""
    print(f"[TEST] Waiting for completion (timeout: {timeout}s)...")
    start = time.time()
    
    while time.time() - start < timeout:
        status = get_status()
        if status and isinstance(status, dict):
            # Check if job running
            running = status.get('running', {})
            if isinstance(running, dict) and running.get('job_id'):
                job_id = running['job_id']
                stage = running.get('stage', 'Unknown')
                progress = running.get('progress', 0)
                print(f"[TEST] Running: {job_id} - {stage} ({progress}%)")
            else:
                # Check history
                history = status.get('history', [])
                if history and len(history) > 0:
                    print(f"[TEST] ✅ Job completed!")
                    return history[0]
        
        time.sleep(3)
    
    print(f"[TEST] ❌ Timeout")
    return None

def verify_metadata():
    """Verify metadata in history.txt."""
    print(f"\n[TEST] Checking history file: {HISTORY_FILE}")
    
    if not HISTORY_FILE.exists():
        print("[TEST] ❌ No history file!")
        return False
    
    lines = HISTORY_FILE.read_text(encoding='utf-8').splitlines()
    
    # Get last entry
    last_entry = None
    for line in reversed(lines):
        if line.strip() and not line.strip().startswith('#'):
            try:
                last_entry = json.loads(line)
                break
            except:
                continue
    
    if not last_entry:
        print("[TEST] ❌ No entries in history!")
        return False
    
    print(f"\n[TEST] Latest history entry:")
    print(json.dumps(last_entry, indent=2))
    
    # Check metadata
    has_title = 'title' in last_entry
    has_channel = 'channel' in last_entry
    has_log = 'log_path' in last_entry
    
    print(f"\n[TEST] Metadata Check:")
    print(f"  Title:    {'✅' if has_title else '❌'} {last_entry.get('title', 'MISSING')}")
    print(f"  Channel:  {'✅' if has_channel else '❌'} {last_entry.get('channel', 'MISSING')}")
    print(f"  Log Path: {'✅' if has_log else '❌'} {last_entry.get('log_path', 'MISSING')}")
    
    all_present = has_title and has_channel and has_log
    
    if all_present:
        print("\n✅✅✅ METADATA FIX VERIFIED!")
    else:
        print("\n❌❌❌ METADATA MISSING!")
    
    return all_present

def main():
    print("=" * 60)
    print("METADATA INTEGRATION TEST")
    print("=" * 60)
    
    # Check server running
    if not check_server():
        print("\n[TEST] ❌ Server not running!")
        print("[TEST] Please start server with: start_bmad.bat")
        return False
    
    print("[TEST] ✅ Server is running")
    
    # Submit job
    job_id = submit_job("https://www.youtube.com/watch?v=jNQXAC9IVRw")
    if not job_id:
        return False
    
    # Wait for completion
    result = wait_for_completion(180)
    if not result:
        return False
    
    # Verify
    success = verify_metadata()
    
    print("\n" + "=" * 60)
    if success:
        print("✅ TEST PASSED!")
    else:
        print("❌ TEST FAILED!")
    print("=" * 60)
    
    return success

if __name__ == "__main__":
    try:
        success = main()
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n[TEST] Interrupted")
        sys.exit(1)
    except Exception as e:
        print(f"\n[TEST] ❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
