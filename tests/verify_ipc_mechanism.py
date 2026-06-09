import sys
import time
import json
import threading
import shutil
from pathlib import Path

# Setup Paths
ROOT_DIR = Path(__file__).parent.parent
MODULES_DIR = ROOT_DIR / "modules"
sys.path.append(str(MODULES_DIR))

# Mock Configuration
JOB_ID = "ipc_test_job_999"
CLIP_IDX = 1
JOB_DIR = ROOT_DIR / "runtime" / "jobs" / JOB_ID

def setup_env():
    if JOB_DIR.exists():
        shutil.rmtree(JOB_DIR)
    JOB_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[SETUP] Created Job Dir: {JOB_DIR}")

def mock_runner_wait_loop():
    print("[RUNNER] Starting Wait Loop...")
    start_time = time.time()
    decision_file = JOB_DIR / f"clip_{CLIP_IDX}_decision.json"
    
    while time.time() - start_time < 10:
        if decision_file.exists():
            print(f"[RUNNER] Found Decision File: {decision_file}")
            with open(decision_file, 'r') as f:
                data = json.load(f)
            print(f"[RUNNER] Read Data: {data}")
            print("[RUNNER] SUCCESS! IPC Verified.")
            return True
        time.sleep(0.5)
    
    print("[RUNNER] Timeout waiting for file.")
    return False

def mock_bot_write_action():
    print("[BOT] Simulating Callback received...")
    time.sleep(2) # Simulate network/user delay
    
    # Logic copied from telegram_service.py
    # Replicating the EXACT path construction logic to verify it
    
    # modules/telegram_service.py logic:
    # ROOT_DIR = Path(__file__).parent.parent (This script mimics that location relative to ROOT)
    # job_dir = ROOT_DIR / "runtime" / "jobs" / job_id
    
    # In this script, ROOT_DIR is already .../BMAD
    target_job_dir = ROOT_DIR / "runtime" / "jobs" / JOB_ID
    
    print(f"[BOT] Calculated Target Dir: {target_job_dir}")
    
    decision_file = target_job_dir / f"clip_{CLIP_IDX}_decision.json"
    
    with open(decision_file, 'w') as f:
        json.dump({
            "action": "approve",
            "user": "test_user",
            "timestamp": time.time()
        }, f)
    
    print(f"[BOT] Wrote decision file to: {decision_file}")

def main():
    print("--- STARTING IPC VERIFICATION ---")
    setup_env()
    
    # Start Runner Thread
    runner_thread = threading.Thread(target=mock_runner_wait_loop)
    runner_thread.start()
    
    # Run Bot Logic
    mock_bot_write_action()
    
    runner_thread.join()
    print("--- TEST COMPLETE ---")
    
    if JOB_DIR.exists():
        shutil.rmtree(JOB_DIR)
        print("[CLEANUP] Removed test dir.")

if __name__ == "__main__":
    main()
