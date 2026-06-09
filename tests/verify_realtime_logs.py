import socketio
import requests
import time
import sys
import threading

# Config
BASE_URL = "http://localhost:5000"
test_passed = False
received_logs = []
target_job_id = None

# Init Client
sio = socketio.Client()

@sio.event
def connect():
    print("✅ Connected to Socket.IO")

@sio.event
def disconnect():
    print("❌ Disconnected")

@sio.on('log')
def on_log(data):
    global test_passed
    print(f"📥 Received Log: {data}")
    received_logs.append(data)
    
    # VERIFICATION LOGIC
    if 'job_id' in data:
        print(f"   --> Found job_id: {data['job_id']}")
        if data['job_id'] == target_job_id:
            print("   --> MATCHES target job ID! Verification SUCCESS.")
            test_passed = True
            sio.disconnect()
    else:
        print("   --> ⚠️  MISSING job_id in log payload!")

def submit_job():
    global target_job_id
    time.sleep(2) # Wait for socket
    print("🚀 Submitting Test Job...")
    try:
        # Use a clearly dummy URL that will fail download but trigger "Initializing" logs first
        res = requests.post(f"{BASE_URL}/submit", json={"url": "https://example.com/test_verify_logs"})
        if res.status_code == 200:
            data = res.json()
            target_job_id = data['job_id']
            print(f"✅ Job Submitted. ID: {target_job_id}")
        else:
            print(f"❌ Submit Failed: {res.text}")
    except Exception as e:
        print(f"❌ Request Error: {e}")

try:
    # Start Submit in Thread
    threading.Thread(target=submit_job, daemon=True).start()
    
    # Connect and Wait
    print("Client connecting...")
    sio.connect(BASE_URL)
    sio.wait() # Waits until disconnect() called in on_log
    
except Exception as e:
    print(f"Client Error: {e}")

if test_passed:
    print("\n🎉 TEST PASSED: Realtime logs contain job_id.")
    sys.exit(0)
else:
    print("\nFAILED: Did not receive valid log with job_id.")
    sys.exit(1)
