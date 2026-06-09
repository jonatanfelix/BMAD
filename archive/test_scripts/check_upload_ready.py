"""
Quick Check - YouTube Upload Readiness
Run this to verify everything is ready for upload
"""

import json
import yaml
from pathlib import Path
from datetime import datetime

def check_all():
    print("=" * 60)
    print("YouTube Upload Readiness Check")
    print("=" * 60)
    print()
    
    all_ok = True
    
    # Check 1: Config
    print("[1/5] Checking config/app_config.yaml...")
    try:
        with open('config/app_config.yaml', 'r') as f:
            config = yaml.safe_load(f)
        
        yt_config = config.get('youtube', {})
        
        # Check enabled
        if not yt_config.get('enabled'):
            print("  [X] youtube.enabled = false")
            all_ok = False
        else:
            print("  [OK] YouTube enabled")
        
        # Check active_profile
        active_profile = yt_config.get('active_profile')
        if not active_profile:
            print("  [!] WARNING: active_profile not set (will use 'default')")
        else:
            print(f"  [OK] Active profile: {active_profile}")
        
        # Check privacy
        privacy = yt_config.get('privacy_status', 'public')
        print(f"  [OK] Privacy: {privacy}")
        
        # Check tags
        tags = yt_config.get('auto_tags', [])
        print(f"  [OK] Auto tags: {tags}")
        
    except Exception as e:
        print(f"  [X] ERROR: {e}")
        all_ok = False
    
    print()
    
    # Check 2: Client Secret
    print("[2/5] Checking client_secret.json...")
    client_secret = Path('config/client_secret.json')
    if not client_secret.exists():
        print("  [X] File not found!")
        all_ok = False
    else:
        print("  [OK] File exists")
        try:
            with open(client_secret, 'r') as f:
                data = json.load(f)
            if 'installed' in data:
                print(f"  [OK] Project: {data['installed'].get('project_id')}")
        except:
            pass
    
    print()
    
    # Check 3: Credentials
    print("[3/5] Checking credentials...")
    creds_file = Path('config/youtube_credentials_javierphantom31gmailcom.json')
    if not creds_file.exists():
        print("  [X] Credentials file not found!")
        print("  [!] Run: python authenticate_youtube_simple.py")
        all_ok = False
    else:
        print("  [OK] File exists")
        try:
            with open(creds_file, 'r') as f:
                creds = json.load(f)
            
            # Check token expiry
            expiry = datetime.fromisoformat(creds['expiry'].replace('Z', '+00:00'))
            now = datetime.now(expiry.tzinfo)
            
            if now < expiry:
                days_left = (expiry - now).days
                hours_left = (expiry - now).seconds // 3600
                if days_left > 0:
                    print(f"  [OK] Token valid ({days_left} days left)")
                else:
                    print(f"  [OK] Token valid ({hours_left} hours left)")
            else:
                print("  [X] Token EXPIRED!")
                print("  [!] Will auto-refresh if refresh_token available")
                all_ok = False
            
            # Check refresh token
            if creds.get('refresh_token'):
                print("  [OK] Has refresh token (auto-refresh enabled)")
            else:
                print("  [X] No refresh token!")
                all_ok = False
                
        except Exception as e:
            print(f"  [X] ERROR reading credentials: {e}")
            all_ok = False
    
    print()
    
    # Check 4: Gemini CLI (for LLM - SEO, Viral Detection)
    print("[4/5] Checking Gemini CLI...")
    try:
        import subprocess
        import os
        cmd = "gemini.cmd" if os.name == 'nt' else "gemini"
        result = subprocess.run([cmd, "--version"], capture_output=True, text=True, timeout=10)
        if result.returncode == 0:
            print(f"  [OK] Gemini CLI found")
        else:
            print("  [X] Gemini CLI returned error")
            all_ok = False
    except FileNotFoundError:
        print("  [X] Gemini CLI not found!")
        print("  [!] Install with: npm install -g @google/gemini-cli")
        all_ok = False
    except Exception as e:
        print(f"  [X] ERROR: {e}")
    
    print()
    
    # Check 5: Telegram
    print("[5/5] Checking Telegram bot...")
    try:
        from dotenv import load_dotenv
        import os
        load_dotenv()
        
        bot_token = os.getenv('TELEGRAM_BOT_TOKEN')
        chat_id = os.getenv('TELEGRAM_CHAT_ID')
        
        if bot_token:
            print("  [OK] Bot token found")
        else:
            print("  [X] TELEGRAM_BOT_TOKEN not set")
            all_ok = False
        
        if chat_id:
            print("  [OK] Chat ID found")
        else:
            print("  [X] TELEGRAM_CHAT_ID not set")
            all_ok = False
            
    except Exception as e:
        print(f"  [X] ERROR: {e}")
        all_ok = False
    
    print()
    print("=" * 60)
    
    if all_ok:
        print("[OK] ALL CHECKS PASSED!")
        print()
        print("You can now:")
        print("1. Submit a YouTube URL via dashboard")
        print("2. Wait for clip in Telegram")
        print("3. Click 'Upload to YouTube' button")
        print("4. Video uploads automatically!")
    else:
        print("[!] SOME CHECKS FAILED")
        print()
        print("Fix the issues above, then:")
        print("1. Restart BMAD: stop.bat && start.bat")
        print("2. Run this check again: python check_upload_ready.py")
    
    print("=" * 60)
    
    return all_ok

if __name__ == "__main__":
    check_all()
    input("\nPress Enter to exit...")
