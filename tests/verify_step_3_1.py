import sys
from pathlib import Path
import time
import subprocess
import json

# Add project root
sys.path.append(str(Path.cwd()))

def verify_queue_loop():
    print("--- 1. Setup ---")
    runtime_dir = Path("runtime")
    queue_file = runtime_dir / "queue.txt"
    history_file = runtime_dir / "history.txt"
    
    # Clean state
    queue_file.write_text("# Queue\n", encoding='utf-8')
    history_file.write_text("# History\n", encoding='utf-8')
    
    # 2. Start Runner in Background
    print("--- 2. Starting Runner (Background) ---")
    process = subprocess.Popen([sys.executable, "runner.py"], 
                               stdout=subprocess.PIPE, 
                               stderr=subprocess.PIPE,
                               text=True,
                               encoding='utf-8') # Ensure UTF-8 pipe
    
    try:
        # Wait for init
        time.sleep(2)
        if process.poll() is not None:
            print("❌ Runner died immediately!")
            print(process.stdout.read())
            print(process.stderr.read())
            sys.exit(1)
            
        # 3. Add Job to Queue
        print("--- 3. Adding Job ---")
        job_url = "https://mock.url/test_3_1"
        # We need options to make run_job fast/safe? 
        # But run_job connects to real internet if not mocked.
        # Wait, runner.py imports modules. We didn't modify modules to be mocked in runner.py source.
        # But `run_job` calls `download_video`.
        # If we provide an invalid URL, `download_video` will fail, and job status becomes FAILED.
        # That is sufficient to verify QueueManager loop works (Pop -> Fail -> Archive).
        
        with open(queue_file, "a", encoding='utf-8') as f:
            f.write(f"\n{job_url} # {{}}\n")
            
        print("Waiting for processing (expecting Failure due to invalid URL)...")
        
        # Poll history file
        start_time = time.time()
        found = False
        while time.time() - start_time < 20:
            if history_file.exists():
                content = history_file.read_text(encoding='utf-8')
                if job_url in content:
                    print("✅ Found job in history.txt!")
                    print(f"Content: {content.splitlines()[-1]}")
                    found = True
                    break
            time.sleep(1)
            
        if not found:
            print("❌ Job not found in history after 20s.")
            print("Queue Content:", queue_file.read_text(encoding='utf-8'))
            sys.exit(1)
            
    finally:
        print("--- 4. Cleanup ---")
        process.terminate()
        try:
            process.wait(timeout=2)
        except:
            process.kill()

if __name__ == "__main__":
    verify_queue_loop()
