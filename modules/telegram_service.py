import os
import sys
import time
import json
import logging
import telebot
import yaml
import threading
from pathlib import Path
from dotenv import load_dotenv

# Fix UTF-8 encoding for Windows console (emojis)
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

# Setup Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("remote_bot.log", encoding='utf-8')
    ]
)
logger = logging.getLogger("TelegramService")

# Load Environment
# Assuming we are running from project root or inside modules
ROOT_DIR = Path(__file__).parent.parent
sys.path.append(str(ROOT_DIR))
load_dotenv(ROOT_DIR / ".env", override=True)

def load_config():
    config_path = ROOT_DIR / "config" / "app_config.yaml"
    if not config_path.exists():
        logger.error(f"Config not found at {config_path}")
        return None
    try:
        raw = yaml.safe_load(config_path.read_text(encoding='utf-8'))
        return raw
    except Exception as e:
        logger.error(f"Failed to load config: {e}")
        return None

def substitute_env(token_str):
    if token_str.startswith("${") and token_str.endswith("}"):
        var = token_str[2:-1]
        return os.environ.get(var, "")
    return token_str

def main():
    print("""
    ╔══════════════════════════════════════════╗
    ║     🤖 BMAD Telegram Worker v1.0         ║
    ║     Running Independent Process          ║
    ╚══════════════════════════════════════════╝
    """)
    
    config = load_config()
    if not config:
        print("❌ Config Load Failed.")
        return

    tg_conf = config.get('telegram', {})
    if not tg_conf.get('enabled', False):
        print("⚠️ Telegram disabled in config.")
        return

    token = substitute_env(tg_conf.get('bot_token', ''))
    chat_id = substitute_env(tg_conf.get('chat_id', ''))

    if not token or ":" not in token:
        print(f"❌ Invalid Token: {token}")
        return

    bot = telebot.TeleBot(token)

    # --- Handlers ---

    @bot.message_handler(commands=['start', 'help'])
    def send_welcome(message):
        logger.info(f"Command /start from {message.chat.id}")
        bot.reply_to(message, "🚀 **BMAD Bot Worker Online**\nThis instance handles approvals & status.")

    @bot.message_handler(commands=['status'])
    def send_status(message):
        # In a separated process, we can't access memory of app.py.
        # Ideally, app.py writes a status.json we can read.
        # For now, just say we are alive.
        bot.reply_to(message, "✅ **System Online**\nRunning in Distributed Mode.\nCheck Dashboard for detailed status.")

    @bot.callback_query_handler(func=lambda call: True)
    def handle_query(call):
        """
        Expected Data Format: 'action:job_id:clip_idx'
        Example: 'approve:job_1738472:1'
        Legacy: 'approve' (Handled as generic)
        """
        try:
            data = call.data
            parts = data.split(':')
            action = parts[0]
            
            logger.info(f"📩 Callback: {data} from {call.from_user.username}")
            
            if len(parts) >= 3:
                job_id = parts[1]
                clip_idx = parts[2]
                
                # Path to write decision
                # ROOT_DIR points to .../BMAD
                # Job files are in ROOT_DIR/runtime/jobs/{job_id}
                job_dir = ROOT_DIR / "runtime" / "jobs" / job_id

                # FIX: Check Shadow Project (Nested) Directory
                if not job_dir.exists():
                    shadow_dir = ROOT_DIR / "BMAD" / "runtime" / "jobs" / job_id
                    if shadow_dir.exists():
                        logger.info(f"👻 Shadow Project Detected: Redirecting to {shadow_dir}")
                        job_dir = shadow_dir
                
                # Verify paths for debugging
                logger.info(f"🔍 Looking for Job Dir at: {job_dir}")

                if job_dir.exists():
                    decision_file = job_dir / f"clip_{clip_idx}_decision.json"
                    
                    with open(decision_file, 'w') as f:
                        json.dump({
                            "action": action, # approve / reject
                            "user": call.from_user.username,
                            "timestamp": time.time()
                        }, f)
                    
                    logger.info(f"✅ Decision written to {decision_file}")
                    
                    # Update Message UI
                    new_text = f"{call.message.caption}\n\n"
                    if action == 'approve':
                        new_text += "✅ APPROVED"
                        
                        # ======== YOUTUBE UPLOAD INTEGRATION ========
                        # Trigger YouTube upload when user approves
                        try:
                            # Import here to avoid circular dependencies
                            from modules.youtube_uploader import YouTubeUploader
                            from modules.seo_generator import SEOGenerator
                            from modules.llm_provider import GroqProvider
                            
                            # Find video file
                            output_video = job_dir / f"output_vertical_{clip_idx}.mp4"
                            transcript_file = job_dir / f"transcript_{clip_idx}.json"
                            
                            if not output_video.exists():
                                logger.error(f"Video file not found: {output_video}")
                                bot.send_message(
                                    call.message.chat.id,
                                    f"❌ **Upload Error**\n\nVideo file tidak ditemukan: `output_vertical_{clip_idx}.mp4`"
                                )
                            else:
                                # Get active YouTube profile
                                active_profile = config.get("youtube", {}).get("active_profile", "default")
                                
                                # Initialize uploader
                                uploader = YouTubeUploader(config, profile=active_profile)
                                
                                # Check authentication
                                if not uploader.is_authenticated():
                                    logger.warning(f"YouTube not authenticated for profile '{active_profile}'")
                                    bot.send_message(
                                        call.message.chat.id,
                                        f"❌ **YouTube Not Authenticated**\n\n"
                                        f"Profile: `{active_profile}`\n"
                                        f"Run: `python authenticate_youtube.py`"
                                    )
                                else:
                                    # Send "uploading" message
                                    upload_msg = bot.send_message(
                                        call.message.chat.id,
                                        "⏳ **Uploading to YouTube...**\n\nPlease wait..."
                                    )
                                    
                                    # Load transcript for SEO
                                    transcript_text = ""
                                    if transcript_file.exists():
                                        try:
                                            with open(transcript_file, 'r', encoding='utf-8') as f:
                                                data = json.load(f)
                                                segments = data.get('segments', [])
                                                transcript_text = ' '.join([s.get('text', '') for s in segments])
                                        except Exception as e:
                                            logger.warning(f"Failed to load transcript: {e}")
                                    
                                    # Generate SEO metadata
                                    try:
                                        provider = GroqProvider()
                                        seo_gen = SEOGenerator(provider)
                                        metadata = seo_gen.generate(transcript_text, context="viral clip")
                                        
                                        title = metadata.get('title', f'Viral Clip {clip_idx} #shorts')
                                        description = metadata.get('description', 'Viral moment!')
                                        tags = metadata.get('tags', [])
                                    except Exception as e:
                                        logger.warning(f"SEO generation failed: {e}. Using defaults.")
                                        title = f"Viral Clip {clip_idx} #shorts"
                                        description = "Viral moment from podcast!"
                                        tags = ["shorts", "viral"]
                                    
                                    # Upload to YouTube
                                    privacy_status = config.get("youtube", {}).get("privacy_status", "public")
                                    
                                    result = uploader.upload_video(
                                        video_path=str(output_video),
                                        title=title,
                                        description=description,
                                        tags=tags,
                                        privacy_status=privacy_status
                                    )
                                    
                                    # Delete "uploading" message
                                    try:
                                        bot.delete_message(call.message.chat.id, upload_msg.message_id)
                                    except:
                                        pass
                                    
                                    # Send result
                                    if result.get('success'):
                                        video_url = result.get('url', '')
                                        video_id = result.get('video_id', '')
                                        
                                        bot.send_message(
                                            call.message.chat.id,
                                            f"✅ **Upload Success!**\n\n"
                                            f"📹 **Title:** {title}\n"
                                            f"🔗 **URL:** {video_url}\n"
                                            f"🆔 **Video ID:** `{video_id}`\n"
                                            f"🔒 **Privacy:** {privacy_status}"
                                        )
                                        
                                        logger.info(f"✅ YouTube Upload Success: {video_url}")
                                    else:
                                        error_msg = result.get('error', 'Unknown error')
                                        bot.send_message(
                                            call.message.chat.id,
                                            f"❌ **Upload Failed**\n\n{error_msg}"
                                        )
                                        logger.error(f"❌ YouTube Upload Failed: {error_msg}")
                        
                        except Exception as e:
                            logger.error(f"YouTube upload error: {e}", exc_info=True)
                            bot.send_message(
                                call.message.chat.id,
                                f"❌ **Upload Error**\n\n```\n{str(e)}\n```"
                            )
                        # ============================================
                        
                    else:
                        new_text += "❌ REJECTED"
                        
                    bot.edit_message_caption(
                        caption=new_text,
                        chat_id=call.message.chat.id,
                        message_id=call.message.message_id,
                        reply_markup=None
                    )
                    bot.answer_callback_query(call.id, f"Marked as {action}")
                else:
                    logger.warning(f"Job Dir not found: {job_dir}")
                    bot.answer_callback_query(call.id, "Error: Job expired or not found.")
            
            else:
                # Legacy or Malformed
                logger.warning(f"Unknown callback format: {data}")
                bot.answer_callback_query(call.id, f"Action recorded: {action}")

        except Exception as e:
            logger.error(f"Callback Error: {e}")

    # --- Debug Handler ---
    @bot.message_handler(func=lambda m: True)
    def debug_logger(message):
        logger.info(f"🔍 DEBUG: Received Message: '{message.text}' from {message.chat.id}")
        if message.text == '/status':
            send_status(message) # Force call
        else:
            bot.reply_to(message, f"DEBUG: I saw '{message.text}'")

    # --- Start Polling ---
    logger.info(f"🤖 Connected as {bot.get_me().first_name}. Polling...")
    
    # Enable Verbose Logging for TeleBot
    telebot.logger.setLevel(logging.DEBUG)

    # Force remove webhook to ensure polling works
    try:
        bot.remove_webhook()
        logger.info("✅ Webhook removed (forcing polling mode).")
    except Exception as e:
        logger.warning(f"⚠️ Failed to remove webhook: {e}")

    # TEST: Send Startup Ping
    if chat_id:
        try:
             bot.send_message(chat_id, "🔔 **DEBUG SYSTEM RESTARTED**\nI cleared webhooks. Please reply to THIS message.")
             logger.info("✅ Startup Ping SENT successfully.")
        except Exception as e:
             logger.error(f"❌ Failed to send Ping: {e}")

    bot.infinity_polling(timeout=10, long_polling_timeout=5)

if __name__ == "__main__":
    main()
