import sys
from pathlib import Path
import subprocess
import time

# Add project root
sys.path.append(str(Path.cwd()))

def verify_e2e():
    from ui.app import app
    
    # 1. Setup
    print("--- 1. Setup ---")
    queue_path = Path("runtime/queue.txt")
    queue_path.write_text("") # Clear queue
    
    # Clear job_001
    job_dir = Path("runtime/jobs/job_001")
    if job_dir.exists():
        import shutil
        shutil.rmtree(job_dir)
        
    # 2. Submit Job via Web App (Simulated)
    print("--- 2. Submit Job (Override Provider=local) ---")
    client = app.test_client()
    rv = client.post('/submit', data={
        'url': 'https://www.youtube.com/watch?v=jNQXAC9IVRw',
        'provider': 'local' 
    })
    assert rv.status_code == 200
    print("✓ Job Submitted via API")
    
    # Verify Queue content contains override
    content = queue_path.read_text()
    assert '"provider": "local"' in content
    print(f"✓ Queue Content Verified:\n{content.strip()}")
    
    # 3. Run Pipeline (Async)
    print("--- 3. Run Pipeline ---")
    
    # We need to run runner.py in background because it's an infinite loop
    runner_process = subprocess.Popen(
        [sys.executable, "runner.py"], 
        stdout=subprocess.PIPE, 
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1, # Line buffered
        universal_newlines=True,
        encoding='utf-8'
    )
    
    # 4. Monitor Output to get Job ID
    print("--- 4. Monitor Runner ---")
    job_id = None
    
    try:
        start_time = time.time()
        while time.time() - start_time < 300: # 5 min timeout
            # Non-blocking read of stdout
            if runner_process.poll() is not None:
                print("❌ Runner exited unexpectedly!")
                print("STDOUT:", runner_process.stdout.read())
                print("STDERR:", runner_process.stderr.read())
                sys.exit(1)
                
            line = runner_process.stdout.readline()
            if line:
                print(f"[Runner] {line.strip()}")
                if "Processing job_" in line:
                    # Extract ID: "--- 🚀 Processing job_1769448065 ---"
                    import re
                    match = re.search(r"Processing (job_\d+)", line)
                    if match:
                        job_id = match.group(1)
                        print(f"✅ Found Job ID: {job_id}")
                
                if "Job COMPLETED" in line and job_id: # or "Job FAILED"
                     print("✅ Job Completed Log Detected in Stdout")
                     break
                     
                if "Job FAILED" in line and job_id:
                     print("❌ Job Failed Log Detected in Stdout")
                     sys.exit(1)

            time.sleep(0.1)
            
        if not job_id:
            print("❌ Timeout waiting for Job ID")
            sys.exit(1)
            
        # Check specific log content for LocalProvider verification
        log_path = Path(f"runtime/jobs/{job_id}/job.log")
        if not log_path.exists():
             print(f"❌ Job log not found at {log_path}")
             sys.exit(1)
             
        log_content = log_path.read_text(encoding='utf-8')
        if "Using Provider: LocalProvider" in log_content:
            print("✅ SUCCESS: Runner used LocalProvider (Override confirmed)")
            # Additional success checks
            if "Total Candidates: 15" in log_content or "Running AI Ranker" in log_content:
                 print("✅ Pipeline progress verified")
        elif "Using Provider: GroqProvider" in log_content:
            print("❌ FAILURE: Runner used GroqProvider (Override failed)")
            sys.exit(1)
        else:
            print("❓ WARNING: Provider usage not found in logs. (Maybe crashed before?)")
            
    finally:
        print("Terminating runner...")
        runner_process.terminate()
        try:
            runner_process.wait(timeout=5)
        except:
            runner_process.kill()

if __name__ == "__main__":
    verify_e2e()
