
import requests
import json
import time

def submit_job():
    url = "http://127.0.0.1:5000/submit"
    payload = {
        "url": "https://www.youtube.com/watch?v=Dz9NsO9whpg",
        "youtube_profile": "javierphantom31@gmail.com", 
        "provider": "gemini", 
        "niche": "auto",
        "skip_subs": False
    }
    
    print(f"Submitting job to {url}...")
    try:
        # Wait for server to be ready
        for i in range(5):
            try:
                requests.get("http://localhost:5000/", timeout=2)
                break
            except:
                print(f"Waiting for server... ({i+1}/5)")
                time.sleep(2)
        
        headers = {'Content-Type': 'application/json'}
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        print(f"Status Code: {response.status_code}")
        print(f"Response: {response.text}")
        
    except Exception as e:
        print(f"Error submitting job: {e}")

if __name__ == "__main__":
    submit_job()
