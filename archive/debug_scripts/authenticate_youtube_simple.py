"""
YouTube Authentication Helper
Generates OAuth2 credentials for YouTube Data API v3
"""

import os
import json
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

# YouTube API Scopes
SCOPES = [
    'https://www.googleapis.com/auth/youtube.upload',
    'https://www.googleapis.com/auth/youtube.readonly'
]

def authenticate():
    """Run OAuth2 flow to generate credentials"""
    
    print("=" * 60)
    print("YouTube Authentication")
    print("=" * 60)
    print()
    print("This will open your browser to log in to Google.")
    print()
    print("Steps:")
    print("1. Select your YouTube account (javierphantom31@gmail.com)")
    print("2. Click 'Allow' to grant permissions")
    print("3. If you see 'Google hasn't verified this app', click:")
    print("   'Advanced' -> 'Go to App (unsafe)'")
    print("   (This is safe - it's your own app)")
    print()
    input("Press Enter to continue...")
    
    client_secret_file = 'config/client_secret.json'
    credentials_file = 'config/youtube_credentials_javierphantom31gmailcom.json'
    
    # Check client_secret exists
    if not os.path.exists(client_secret_file):
        print(f"\n[X] ERROR: {client_secret_file} not found!")
        print()
        print("Get your client_secret.json from:")
        print("https://console.cloud.google.com/apis/credentials")
        print()
        print("1. Go to project: verdant-sprite-485604-v3")
        print("2. Click 'Download OAuth client'")
        print("3. Save as 'config/client_secret.json'")
        input("\nPress Enter to exit...")
        return
    
    try:
        # Run OAuth2 flow
        print("\n[...] Starting authentication flow...")
        print("[...] Browser will open in 3 seconds...")
        
        flow = InstalledAppFlow.from_client_secrets_file(
            client_secret_file, 
            SCOPES
        )
        
        # This will open browser
        credentials = flow.run_local_server(
            port=8080,
            prompt='consent',
            success_message='Authentication successful! You can close this window.'
        )
        
        # Save credentials
        creds_data = {
            'token': credentials.token,
            'refresh_token': credentials.refresh_token,
            'token_uri': credentials.token_uri,
            'client_id': credentials.client_id,
            'client_secret': credentials.client_secret,
            'scopes': credentials.scopes,
            'universe_domain': 'googleapis.com',
            'account': 'javierphantom31@gmail.com',
            'expiry': credentials.expiry.isoformat()
        }
        
        # Save to file
        os.makedirs('config', exist_ok=True)
        with open(credentials_file, 'w') as f:
            json.dump(creds_data, f, indent=2)
        
        print()
        print("=" * 60)
        print("[OK] Authentication SUCCESS!")
        print("=" * 60)
        print()
        print(f"[OK] Credentials saved to: {credentials_file}")
        print(f"[OK] Token expires: {credentials.expiry.strftime('%Y-%m-%d %H:%M:%S UTC')}")
        print()
        print("Scopes granted:")
        for scope in credentials.scopes:
            scope_name = scope.split('/')[-1]
            print(f"   [OK] {scope_name}")
        
        print()
        print("[OK] YouTube upload is now enabled!")
        print()
        print("Next steps:")
        print("1. Process a video: python runner.py <youtube_url>")
        print("2. Approve clip via Telegram bot")
        print("3. Click 'Upload to YouTube' button")
        print("4. Video uploads automatically!")
        
    except Exception as e:
        print(f"\n[X] ERROR: Authentication failed")
        print(f"[X] {e}")
        print()
        print("Common issues:")
        print("- Port 8080 is already in use")
        print("- Browser blocked popup")
        print("- Wrong Google account selected")
        print("- Permissions not granted")
    
    print()
    input("Press Enter to exit...")

if __name__ == "__main__":
    authenticate()
