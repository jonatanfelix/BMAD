import requests
import time
import sys

BASE_URL = "http://localhost:5000"
FRONTEND_URL = "http://localhost:5173"
TEST_URL = "https://www.youtube.com/watch?v=aaFSa3lAZpc"

def log(msg):
    print(f"[TEST] {msg}")

def check_frontend():
    try:
        log(f"Checking Frontend at {FRONTEND_URL}...")
        res = requests.get(FRONTEND_URL)
        if res.status_code == 200:
            log("✅ Frontend is responding (HTTP 200)")
        else:
            log(f"⚠️ Frontend returned {res.status_code}")
    except Exception as e:
        log(f"❌ Frontend check failed: {e}")

def submit_job():
    log(f"Submitting Job: {TEST_URL}")
    try:
        res = requests.post(f"{BASE_URL}/submit", data={"url": TEST_URL, "provider": "groq"})
        if res.status_code == 200:
            log("✅ Job Submitted Successfully")
            return True
        else:
            log(f"❌ Submission Failed: {res.text}")
            return False
    except Exception as e:
        log(f"❌ Submission Error: {e}")
        return False

def monitor_jobs():
    log("Monitoring Jobs... (Ctrl+C to stop)")
    last_status = {}
    
    # Wait loop
    start_time = time.time()
    while time.time() - start_time < 300: # 5 mins max
        try:
            res = requests.get(f"{BASE_URL}/api/status")
            data = res.json()
            
            running = data.get("running", [])
            queue = data.get("queue", [])
            history = data.get("history", []) # Usually incomplete in simple status?
            
            # Check running
            if running:
                for job in running:
                    jid = job['job_id']
                    prog = job.get('progress', '0%')
                    if last_status.get(jid) != prog:
                        log(f"🚀 Job {jid} Running: {prog}")
                        last_status[jid] = prog
            
            # Check history for recent completion
            # (My api/status in job_store might verify history?)
            # The simple mock in app.py returns full history.
            
            # Look for our URL in history
            found = False
            for item in history:
                if "aaFSa3lAZpc" in item['url'] or TEST_URL in item['url']:
                    if item['status'] == 'COMPLETED':
                        log(f"✅ Job COMPLETED! URL: {item['url']}")
                        log(f"🎉 SUCCESS. Video processed.")
                        return True
                    elif item['status'] == 'FAILED':
                        log(f"❌ Job FAILED.")
                        return False
                    else:
                        # Maybe still processing but listed in history as PENDING?
                        pass
            
            if not running and not queue and not found:
                log("⚠️ No active jobs and not found in history yet...")
            
            time.sleep(2)
            
        except Exception as e:
            log(f"Error polling: {e}")
            time.sleep(2)

if __name__ == "__main__":
    check_frontend()
    if submit_job():
        monitor_jobs()
