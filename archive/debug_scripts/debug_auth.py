import sys
import os
from pathlib import Path
import yaml
import logging

# Setup Logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("DebugAuth")

# Setup Paths
ROOT_DIR = Path(__file__).parent.absolute()
sys.path.append(str(ROOT_DIR))

from modules.youtube_uploader import YouTubeUploader

def debug_auth():
    print("="*60)
    print("🐛 BMAD Debug Auth Script")
    print("="*60)
    
    config_path = ROOT_DIR / "config" / "app_config.yaml"
    if not config_path.exists():
        print(f"❌ Config file not found: {config_path}")
        return

    print(f"📂 Loading config from: {config_path}")
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
    except Exception as e:
        print(f"❌ Failed to load config: {e}")
        return

    # Profile to test
    profile_name = "javierphantom31@gmail.com"
    print(f"👤 Testing Profile: {profile_name}")

    # Add profile to config temporarily for the uploader class
    if 'youtube' not in config: config['youtube'] = {}
    if 'profiles' not in config['youtube']: config['youtube']['profiles'] = {}
    
    # We set the expected path manually
    safe_name = "".join(c for c in profile_name if c.isalnum() or c in ('_','-'))
    cred_filename = f"config/youtube_credentials_{safe_name}.json"
    
    config['youtube']['profiles'][profile_name] = cred_filename
    
    print(f"🔑 Target Credentials File: {cred_filename}")

    try:
        uploader = YouTubeUploader(config, profile=profile_name)
    except Exception as e:
        print(f"❌ Failed to instantiate uploader: {e}")
        return

    print("🚀 Starting Authentication Flow...")
    print("👉 A browser window should open. Please login.")
    print("⏳ Waiting for result...")
    
    try:
        success = uploader.authenticate()
        if success:
            print("✅ Authentication SUCCEEDED!")
            print(f"💾 Token saved to: {uploader.credentials_file}")
            # We don't save to app_config.yaml here to avoid messing with server state, 
            # but the file verification is what matters.
        else:
            print("❌ Authentication FAILED (returned False).")
            print("Check if client_secret.json is valid and correct type (Desktop App).")
    except Exception as e:
        print(f"❌ Exception during authenticate: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    debug_auth()
