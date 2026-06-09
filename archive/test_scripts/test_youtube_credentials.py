"""
Test YouTube Credentials and Refresh Token
This script checks if YouTube credentials are valid and refreshes them if needed.
"""

import json
import os
from datetime import datetime, timezone
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

def check_and_refresh_credentials():
    """Check YouTube credentials and refresh if expired"""
    
    creds_file = 'config/youtube_credentials_javierphantom31gmailcom.json'
    
    print("=" * 60)
    print("YouTube Credentials Check & Refresh")
    print("=" * 60)
    print()
    
    # Load credentials
    if not os.path.exists(creds_file):
        print(f"❌ ERROR: Credentials file not found: {creds_file}")
        return False
    
    with open(creds_file, 'r') as f:
        creds_data = json.load(f)
    
    # Create credentials object
    credentials = Credentials(
        token=creds_data['token'],
        refresh_token=creds_data.get('refresh_token'),
        token_uri=creds_data['token_uri'],
        client_id=creds_data['client_id'],
        client_secret=creds_data['client_secret'],
        scopes=creds_data['scopes']
    )
    
    # Check expiry
    expiry = datetime.fromisoformat(creds_data['expiry'].replace('Z', '+00:00'))
    now = datetime.now(timezone.utc)
    
    print(f"[*] Account: javierphantom31@gmail.com")
    print(f"[*] Token Expiry: {expiry.strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print(f"[*] Current Time: {now.strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print()
    
    if now < expiry:
        print(f"[OK] Token is VALID ({(expiry - now).days} days remaining)")
    else:
        print(f"[!] Token EXPIRED ({abs((expiry - now).days)} days ago)")
        
        if credentials.refresh_token:
            print()
            print("[...] Refreshing token...")
            try:
                credentials.refresh(Request())
                print("[OK] Token refresh SUCCESS!")
                
                # Save refreshed credentials
                creds_data['token'] = credentials.token
                creds_data['expiry'] = credentials.expiry.isoformat()
                
                with open(creds_file, 'w') as f:
                    json.dump(creds_data, f, indent=2)
                
                print(f"[OK] Saved new token (expires: {credentials.expiry.strftime('%Y-%m-%d %H:%M:%S UTC')})")
                
            except Exception as e:
                print(f"[X] Token refresh FAILED: {e}")
                return False
        else:
            print("[X] No refresh token available. Need to re-authenticate.")
            print()
            print("Run: python authenticate_youtube.py")
            return False
    
    print()
    print("[*] Scopes:")
    for scope in creds_data['scopes']:
        scope_name = scope.split('/')[-1]
        print(f"   [OK] {scope_name}")
    
    # Test API connection
    print()
    print("[...] Testing YouTube API connection...")
    try:
        youtube = build('youtube', 'v3', credentials=credentials)
        
        # Get channel info
        response = youtube.channels().list(
            part='snippet,statistics',
            mine=True
        ).execute()
        
        if response.get('items'):
            channel = response['items'][0]
            snippet = channel['snippet']
            stats = channel['statistics']
            
            print("[OK] API connection SUCCESS!")
            print()
            print("[*] Channel Info:")
            print(f"   Name: {snippet['title']}")
            print(f"   Subscribers: {stats.get('subscriberCount', 'Hidden')}")
            print(f"   Videos: {stats.get('videoCount', '0')}")
            print(f"   Views: {stats.get('viewCount', '0')}")
            print()
            print("[*] Upload Quota:")
            print(f"   Daily Upload Limit: 6 videos/day (default)")
            print(f"   Max Video Size: 256 GB")
            print(f"   Max Duration: 12 hours")
            
        else:
            print("[!] API connected but no channel found")
            
    except Exception as e:
        print(f"[X] API test FAILED: {e}")
        return False
    
    print()
    print("=" * 60)
    print("[OK] ALL CHECKS PASSED - Credentials are ready to use!")
    print("=" * 60)
    
    return True

if __name__ == "__main__":
    success = check_and_refresh_credentials()
    
    if success:
        print()
        print("[OK] Next Steps:")
        print("   1. Upload is now enabled in Telegram")
        print("   2. Process a video and approve via Telegram")
        print("   3. Click 'Upload to YouTube' button")
        print("   4. Video will upload automatically!")
    else:
        print()
        print("[!] Fix Required:")
        print("   Run: python authenticate_youtube.py")
        print("   This will generate new credentials")
    
    input("\nPress Enter to exit...")
