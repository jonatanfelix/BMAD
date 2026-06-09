import requests
import sys

try:
    url = "http://localhost:51358/api/settings/import-profile"
    files = {'file': ('dummy_creds.json', '{"client_id": "test"}', 'application/json')}
    data = {'name': 'test_user_c'}
    
    print(f"Uploading to {url}...")
    r = requests.post(url, files=files, data=data)
    
    print(f"Status: {r.status_code}")
    print(f"Response: {r.text}")
    
    if r.status_code == 200:
        print("SUCCESS")
    else:
        print("FAILED")
        sys.exit(1)
except Exception as e:
    print(f"Error: {e}")
    sys.exit(1)
