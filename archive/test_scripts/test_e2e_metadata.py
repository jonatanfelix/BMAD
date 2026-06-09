"""
END-TO-END INTEGRATION TEST
Proves metadata fix works by:
1. Starting fresh server
2. Submitting job via API
3. Waiting for completion
4. Verifying metadata in history.txt
"""
import sys
import time
import json
import subprocess
from pathlib import Path
import requests
import psutil

PROJECT_ROOT = Path(__file__).parent
HISTORY_FILE = PROJECT_ROOT / "runtime" / "history.txt"
START_SCRIPT = PROJECT_ROOT.parent / "start_bmad.bat"
SERVER_URL = "http://localhost:7777"

def kill_python_processes():
    """Kill all Python processes."""
    print("[TEST] Killing all Python processes...")
    for proc in psutil.process_iter(['name']):
        try:
            if proc.info['name'] == 'python.exe':
                proc.kill()
        except:
            pass
    time.sleep(2)
    print("[TEST] ✅ All Python processes killed")

def start_server():
    """Start the BMAD server."""
    print(f"[TEST] Starting server via {START_SCRIPT}...")
    subprocess.Popen(
        [str(START_SCRIPT)],
        cwd=str(START_SCRIPT.parent),
        shell=True,
        creationflags=subprocess.CREATE_NEW_CONSOLE
    )
    
    # Wait for server to be ready
    print("[TEST] Waiting for server to start...")
    for i in range(30):
        try:
            response = requests.get(f"{SERVER_URL}/api/status", timeout=2)
            if response.status_code == 200:
                print(f"[TEST] ✅ Server ready after {i+1} seconds")
                return True
        except:
            time.sleep(1)
    
    print("[TEST] ❌ Server failed to start in 30 seconds")
    return False

def submit_job(url):
    """Submit a job via API."""
    print(f"[TEST] Submitting job: {url}")
    payload = {
        "url": url,
        "provider": "groq",
        "youtube_profile": "default"
    }
    
    response = requests.post(f"{SERVER_URL}/api/submit", json=payload)
    if response.status_code == 200:
        result = response.json()
        print(f"[TEST] ✅ Job submitted: {result}")
        return result.get('job_id')
    else:
        print(f"[TEST] ❌ Submit failed: {response.status_code} {response.text}")
        return None

def wait_for_completion(timeout=120):
    """Wait for job to complete."""
    print(f"[TEST] Waiting for job completion (timeout: {timeout}s)...")
    start_time = time.time()
    
    while time.time() - start_time < timeout:
        try:
            response = requests.get(f"{SERVER_URL}/api/status")
            if response.status_code == 200:
                data = response.json()
                
                # Check if job is running
                if data.get('running', {}).get('job_id'):
                    job_id = data['running']['job_id']
                    stage = data['running'].get('stage', 'Unknown')
                    progress = data['running'].get('progress', 0)
                    print(f"[TEST] Job {job_id} running: {stage} ({progress}%)")
                else:
                    # Check history for completed job
                    history = data.get('history', [])
                    if history:
                        latest = history[0]
                        print(f"[TEST] ✅ Job completed: {latest.get('job_id')}")
                        return latest
                    
        except Exception as e:
            print(f"[TEST] Status check error: {e}")
        
        time.sleep(3)
    
    print(f"[TEST] ❌ Timeout after {timeout}s")
    return None

def verify_history_metadata():
    """Verify metadata in history.txt."""
    print(f"[TEST] Verifying history file: {HISTORY_FILE}")
    
    if not HISTORY_FILE.exists():
        print("[TEST] ❌ History file doesn't exist!")
        return False
    
    lines = HISTORY_FILE.read_text(encoding='utf-8').splitlines()
    if not lines:
        print("[TEST] ❌ History file is empty!")
        return False
    
    # Get last non-empty line
    last_line = None
    for line in reversed(lines):
        if line.strip() and not line.strip().startswith('#'):
            last_line = line
            break
    
    if not last_line:
        print("[TEST] ❌ No valid entries in history!")
        return False
    
    try:
        entry = json.loads(last_line)
        print(f"[TEST] Latest history entry:")
        print(json.dumps(entry, indent=2))
        
        # Check for metadata fields
        has_title = 'title' in entry
        has_channel = 'channel' in entry
        has_log_path = 'log_path' in entry
        
        print(f"\n[TEST] Metadata Check:")
        print(f"  - Title:    {'✅' if has_title else '❌'} {entry.get('title', 'MISSING')}")
        print(f"  - Channel:  {'✅' if has_channel else '❌'} {entry.get('channel', 'MISSING')}")
        print(f"  - Log Path: {'✅' if has_log_path else '❌'} {entry.get('log_path', 'MISSING')}")
        
        if has_title and has_channel and has_log_path:
            print("\n[TEST] ✅✅✅ METADATA FIX VERIFIED! ALL FIELDS PRESENT!")
            return True
        else:
            print("\n[TEST] ❌❌❌ METADATA MISSING!")
            return False
            
    except json.JSONDecodeError as e:
        print(f"[TEST] ❌ Failed to parse history entry: {e}")
        return False

def main():
    print("=" * 60)
    print("BMAD METADATA INTEGRATION TEST")
    print("=" * 60)
    
    # Step 1: Clean environment
    kill_python_processes()
    
    # Step 2: Start server
    if not start_server():
        print("\n[TEST] ❌ FAILED: Server didn't start")
        return False
    
    # Step 3: Submit job
    test_url = "https://www.youtube.com/watch?v=9xo4pOaTsxY"
    job_id = submit_job(test_url)
    if not job_id:
        print("\n[TEST] ❌ FAILED: Job submission failed")
        return False
    
    # Step 4: Wait for completion
    result = wait_for_completion(timeout=180)
    if not result:
        print("\n[TEST] ❌ FAILED: Job didn't complete")
        return False
    
    # Step 5: Verify metadata
    success = verify_history_metadata()
    
    print("\n" + "=" * 60)
    if success:
        print("✅✅✅ TEST PASSED! METADATA FIX WORKS!")
    else:
        print("❌❌❌ TEST FAILED! METADATA STILL MISSING!")
    print("=" * 60)
    
    return success

if __name__ == "__main__":
    try:
        success = main()
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n[TEST] Test interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n[TEST] ❌ Test crashed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
