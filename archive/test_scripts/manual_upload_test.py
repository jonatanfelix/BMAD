import yaml
import logging
import sys
import os
from pathlib import Path


def main() -> int:
    # Add root to sys.path
    sys.path.append(str(Path.cwd()))

    try:
        from modules.youtube_uploader import YouTubeUploader
    except ImportError:
        # Try to add current directory to path if running from same dir
        sys.path.append(os.getcwd())
        from modules.youtube_uploader import YouTubeUploader

    # Setup logging
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger("manual_upload")
    _ = logger  # keep for local debugging

    # Load Config
    config_path = Path("config/app_config.yaml")
    if not config_path.exists():
        print(f"Config not found at {config_path}")
        return 1

    with open(config_path, "r") as f:
        config = yaml.safe_load(f)

    # Define variables
    video_path = r"C:\Users\jonatan\Downloads\autoclip.up\BMAD\BMAD\runtime\jobs\job_1769938947\output_vertical_4.mp4"
    if not Path(video_path).exists():
        print(f"Video not found: {video_path}")
        return 1

    # FORCE PROFILE: javierphantom31@gmail.com
    # Check if profile exists in config
    profiles = config.get("youtube", {}).get("profiles", {})
    profile_name = "javierphantom31@gmail.com"

    if profile_name not in profiles:
        print(f"Profile {profile_name} not found in config! Available: {list(profiles.keys())}")
        return 1

    print("--- Manual Upload Test ---")
    print(f"Target: {video_path}")
    print(f"Profile: {profile_name}")

    # Initialize Uploader
    try:
        uploader = YouTubeUploader(config, profile=profile_name)
        print(f"Uploader Initialized. Creds File: {uploader.credentials_file}")
    except Exception as e:
        print(f"Failed to init uploader: {e}")
        return 1

    # Check Auth
    if not uploader.is_authenticated():
        print("❌ Not authenticated! Attempting to verify...")
    else:
        print("✅ Authenticated locally.")

    # Verification
    verify = uploader.verify_channel()
    if not verify.get("success"):
        print(f"❌ Channel Verification failed: {verify}")
        return 1
    print(f"✅ Verified Channel: {verify.get('title')}")

    # Upload
    title = "Manual Upload Test: Vertical 4"
    desc = "Testing manual upload recovery."
    tags = ["test", "debug"]

    print("🚀 Starting Upload (UNLISTED)...")
    result = uploader.upload_video(video_path, title, desc, tags=tags, privacy_status="unlisted")
    print(f"Result: {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
