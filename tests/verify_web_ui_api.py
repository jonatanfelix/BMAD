import requests
import time
import sys
import json

BASE_URL = "http://localhost:5000"
TEST_URL = "https://www.youtube.com/watch?v=aPfxom-N1LM"

def test_web_ui_flow():
    print(f"🌐 Connecting to BMAD Dashboard at {BASE_URL}...")
    
    # 1. Check Health
    try:
        r = requests.get(f"{BASE_URL}/api/status")
        if r.status_code != 200:
            print(f"❌ Dashboard unavailable: {r.status_code}")
            return
        print("✅ Dashboard Online")
    except Exception as e:
        print(f"❌ Connection Failed: {e}")
        return

    # 2. Submit Job
    print(f"\n📤 Submitting Job via API (Simulating 'Submit' button)...")
    payload = {
        "url": TEST_URL,
        "provider": "groq",
        "skip_subs": False,  # We want to test subs
        "niche": "podcast"
    }
    
    r = requests.post(f"{BASE_URL}/submit", json=payload)
    if r.status_code != 200:
        print(f"❌ Submission Failed: {r.text}")
        return
    
    data = r.json()
    job_id = data.get('job_id')
    print(f"✅ Job Submitted! ID: {job_id}")
    
    # 3. Monitor Progress
    print(f"\n👀 Monitoring Job Status...")
    start_time = time.time()
    last_stage = ""
    
    while True:
        try:
            r = requests.get(f"{BASE_URL}/api/status")
            status_data = r.json()
            
            # Find our job
            job = None
            # Check waiting approval first
            for p in status_data.get('pending', []):
                if p['job_id'] == job_id:
                    job = p
                    job['status'] = 'WAITING_APPROVAL' # Normalize
                    break
            
            # Check running
            if not job:
                for r_job in status_data.get('running', []):
                    if r_job['job_id'] == job_id:
                        job = r_job
                        break
            
            if not job:
                # Check history?
                # For now assume if missing it might be finishing or failed
                print(f"⚠️ Job {job_id} not found in active list. Checking history...")
                # (Optional check history, but let's wait a bit)
                
            if job:
                stage = job.get('stage', 'Unknown')
                status = job.get('status', 'Unknown')
                progress = job.get('progress', 0)
                
                if stage != last_stage:
                    print(f"   ➡️ Status: {status} | Stage: {stage} ({progress}%)")
                    last_stage = stage
                
                if status == "WAITING_APPROVAL":
                    print(f"\n✨ Job reached WAITING_APPROVAL!")
                    
                    # 4. Approve Job
                    print(f"👍 Sending Approval Request...")
                    approve_r = requests.post(f"{BASE_URL}/api/jobs/{job_id}/approve", json={})
                    if approve_r.status_code == 200:
                        print("✅ Job Approved via API.")
                    else:
                        print(f"❌ Approval Failed: {approve_r.text}")
                    
                    # Wait for resumption
                    time.sleep(2)
                    continue

                if status == "COMPLETED" or stage == "DONE":
                    print(f"\n✅ Job COMPLETED Successfully!")
                    break
                    
                if status == "FAILED":
                    print(f"\n❌ Job FAILED.")
                    break
            
            time.sleep(2)
            
            if time.time() - start_time > 600: # 10 min timeout
                print("❌ Timeout waiting for job.")
                break
                
        except KeyboardInterrupt:
            break
        except Exception as e:
            print(f"Error polling: {e}")
            time.sleep(2)

if __name__ == "__main__":
    test_web_ui_flow()
