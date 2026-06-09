
import os
import sys
import logging
import time
from pathlib import Path
from dotenv import load_dotenv

# Add project root to path
sys.path.append(str(Path(__file__).parent))

from modules.telegram_bot import TelegramApprovalBot

# Setup concise logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def test_send_and_wait():
    # Load Environment
    load_dotenv(override=True)
    
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    
    if not token or not chat_id:
        logger.error("❌ Missing Token or Chat ID in .env")
        return

    logger.info(f"🔑 Token: {token[:5]}... | Chat ID: {chat_id}")

    # Initialize Bot
    bot = TelegramApprovalBot(token, chat_id)
    
    # Find a real video dynamically
    base_dir = Path(__file__).parent / "runtime" / "jobs"
    video_path = next(base_dir.rglob("*.mp4"), None)
    
    if not video_path:
        logger.error(f"❌ No video found in {base_dir}")
        return
        
    logger.info(f"🎥 Found Test Video: {video_path}")

    # Simulate Runner Sending Video
    logger.info("📤 Test Sending Video...")
    job_id = "test_job_123"
    clip_idx = 99
    
    msg = bot.send_video_for_approval(
        str(video_path), 
        caption=f"🧪 SYSTEM TEST: IPC Core-Bot Integration\nJob: {job_id}\nClip: {clip_idx}",
        job_id=job_id,
        clip_idx=clip_idx
    )
    
    if msg:
        logger.info(f"✅ Video Sent Successfully! Message ID: {msg.message_id}")
        logger.info("ℹ️ IPC Mode requires 'telegram_service.py' to handle the callback.")
        logger.info("ℹ️ Since we are just testing SENDING, this test is PASSED.")
    else:
        logger.error("❌ Failed to send video.")

if __name__ == "__main__":
    test_send_and_wait()
