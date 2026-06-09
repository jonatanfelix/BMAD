import sys
import logging
from pathlib import Path
import yaml

# Add project root to path
sys.path.append(str(Path.cwd()))

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("auth_helper")

def authenticate():
    print("\n🎥 YouTube Uploader - One-Time Authentication\n")
    print("This script will open your web browser to log in to Google.")
    print("1. Select the account associated with your YouTube channel.")
    print("2. Allow the requested permissions (Manage your YouTube videos).")
    print("3. If you see 'Google hasn't verified this app', click 'Advanced' > 'Go to App (unsafe)' (since this is your personal app).")
    print("-" * 50)
    
    try:
        from modules.youtube_uploader import YouTubeUploader
    except ImportError as e:
        print(f"❌ Error: Could not import YouTube module. Dependencies missing? ({e})")
        return

    # Load config to get paths
    try:
        with open("config/app_config.yaml", "r") as f:
            config_raw = yaml.safe_load(f)
    except Exception as e:
        print(f"❌ Error loading config: {e}")
        return

    uploader = YouTubeUploader(config_raw)
    if uploader.authenticate():
        logger.info("✅ YouTube authentication successful.")
    else:
        logger.error("❌ YouTube authentication failed.")

if __name__ == "__main__":
    authenticate()
