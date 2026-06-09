import requests
import sys

try:
    url = "http://localhost:57607/api/settings/verify-profile"
    
    # Test valid profile (but might fail auth if no creds)
    print(f"Verifying 'test_user_c' on {url}...")
    r = requests.post(url, json={'profile': 'test_user_c'})
    
    print(f"Status: {r.status_code}")
    print(f"Response: {r.json()}")
    
    # We expect a JSON response. 
    # If standard error (success=False), that's fine for this test as long as it handles it gracefully.
    if r.status_code in [200, 400] and 'success' in r.json():
        print("SUCCESS: Endpoint responded with structured result.")
    else:
        print("FAILED: Endpoint failed to return valid structure.")
        sys.exit(1)
        
except Exception as e:
    print(f"Error: {e}")
    sys.exit(1)
