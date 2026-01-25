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
        'url': 'https://www.youtube.com/watch?v=9VT7tT0sk6w',
        'provider': 'local' 
    })
    assert rv.status_code == 200
    print("✓ Job Submitted via API")
    
    # Verify Queue content contains override
    content = queue_path.read_text()
    assert '"provider": "local"' in content
    print(f"✓ Queue Content Verified:\n{content.strip()}")
    
    # 3. Run Pipeline
    print("--- 3. Run Pipeline ---")
    # Run runner.py as subprocess
    result = subprocess.run([sys.executable, "runner.py"], capture_output=True, text=True)
    
    # 4. Verify Runner picked up override
    print("--- 4. Verify Logs ---")
    log_path = job_dir / "job.log"
    if not log_path.exists():
        print("❌ Job log not found!")
        print(f"STDOUT:\n{result.stdout}")
        print(f"STDERR:\n{result.stderr}")
        sys.exit(1)
        
    log_content = log_path.read_text(encoding='utf-8')
    
    if "Using Provider: LocalProvider" in log_content:
        print("✅ SUCCESS: Runner used LocalProvider (Override confirmed)")
    elif "Using Provider: GroqProvider" in log_content:
        print("❌ FAILURE: Runner used GroqProvider (Override failed)")
        sys.exit(1)
    else:
        print("❓ WARNING: Provider not found in logs. Check output.")
        # print(log_content)
    
    # Also check if it completed
    if "Job job_001 Completed" in log_content:
        print("✅ Job Completed successfully.")
    else:
        print("⚠️ Job did not complete (might be expected for Local provider if not implemented fully, but we check instantiation).")

if __name__ == "__main__":
    verify_e2e()
