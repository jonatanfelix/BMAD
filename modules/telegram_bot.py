import logging
import time
import os
import subprocess
import math
import json
from pathlib import Path

try:
    import telebot
    from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
except Exception:  # pragma: no cover
    telebot = None
    InlineKeyboardMarkup = None
    InlineKeyboardButton = None

logger = logging.getLogger(__name__)

def get_video_duration(video_path):
    """Get video duration in seconds using ffprobe."""
    try:
        cmd = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return float(result.stdout)
    except Exception as e:
        logger.error(f"Failed to get video duration: {e}")
        return None

def compress_video(input_path, output_path, target_size_mb=19, min_video_kbits=120):
    """
    Compress video to target size (MB) using Two-Pass encoding (or single pass CRF/Bitrate).
    Here we use Single Pass with calculated bitrate for speed/simplicity.
    """
    try:
        duration = get_video_duration(input_path)
        if not duration:
            return False
        
        # Calculate target bitrate
        # Target Size (bits) = MB * 8 * 1024 * 1024
        target_total_bits = target_size_mb * 8 * 1024 * 1024
        # Use lower audio bitrate for long clips to fit Telegram limits better.
        audio_kbits = 96 if duration <= 120 else 64
        audio_bitrate = audio_kbits * 1024
        audio_bits = audio_bitrate * duration
        
        video_bits = target_total_bits - audio_bits
        video_bitrate = video_bits / duration
        
        # Convert to kbits for ffmpeg
        video_kbits = int(video_bitrate / 1024)
        
        # Safety buffer
        video_kbits = max(int(min_video_kbits), video_kbits)
        
        logger.info(f"📉 Compressing video to {target_size_mb}MB (Duration: {duration}s, Target V-Bitrate: {video_kbits}k)...")
        
        cmd = [
            "ffmpeg", "-y",
            "-i", str(input_path),
            "-c:v", "libx264",
            "-b:v", f"{video_kbits}k",
            "-maxrate", f"{int(video_kbits * 1.5)}k",
            "-bufsize", f"{int(video_kbits * 2)}k",
            "-vf", "scale=-2:720", # Resize to 720p, keep aspect, width%2=0
            "-c:a", "aac",
            "-b:a", f"{audio_kbits}k",
            str(output_path)
        ]
        
        # Run compression
        subprocess.run(cmd, check=True, capture_output=True)
        return True
        
    except subprocess.CalledProcessError as e:
        logger.error(f"FFmpeg compression failed: {e.stderr}")
        return False
    except Exception as e:
        logger.error(f"Compression error: {e}")
        return False


def create_preview_clip(input_path, output_path, max_seconds=45):
    """Create short preview clip for Telegram approval fallback."""
    try:
        cmd = [
            "ffmpeg", "-y",
            "-i", str(input_path),
            "-t", str(int(max_seconds)),
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "24",
            "-c:a", "aac",
            "-b:a", "96k",
            str(output_path),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        return Path(output_path).exists()
    except Exception as e:
        logger.warning(f"Preview clip creation failed: {e}")
        return False

class TelegramApprovalBot:
    def __init__(self, token, chat_id):
        if telebot is None:
            raise ImportError(
                "Telegram bot dependencies not installed. Install pyTelegramBotAPI (telebot) to use TelegramApprovalBot."
            )
        self.bot = telebot.TeleBot(token)
        self.chat_id = chat_id
        self.approval_status = {}  # Map message_id -> True/False/None

    def send_video_for_approval(self, video_path: str, caption: str = "Video Approval Required", job_id=None, clip_idx=None):
        """
        Sends the video to the strict chat_id with Approve/Reject buttons.
        Callback Data Format: 'action:job_id:clip_idx' (if args provided)
        Returns the message object if successful, None otherwise.
        """
        if not Path(video_path).exists():
            logger.error(f"Video file not found: {video_path}")
            return None

        try:
            # Construct Callback Data
            cb_approve = "approve"
            cb_reject = "reject"
            
            if job_id and clip_idx is not None:
                cb_approve = f"approve:{job_id}:{clip_idx}"
                cb_reject = f"reject:{job_id}:{clip_idx}"

            markup = InlineKeyboardMarkup()
            markup.row_width = 2
            markup.add(
                InlineKeyboardButton("✅ Upload to YouTube", callback_data=cb_approve),
                InlineKeyboardButton("❌ Discard", callback_data=cb_reject)
            )

            # Check file size (Telegram limit ~20-50MB depending on bot/user)
            # Reliable limit for Bots sending Video via API is 50MB, but 20MB ensures auto-play/preview.
            # Fix Bug #83: Hardcoded Magic Numbers
            TELEGRAM_LIMIT_MB = 20
            MAX_SIZE_BYTES = TELEGRAM_LIMIT_MB * 1024 * 1024 
            
            file_size = os.path.getsize(video_path)
            final_video_path = video_path
            temp_files = []
            
            if file_size > MAX_SIZE_BYTES:
                logger.warning(f"⚠️ Video size ({file_size/1024/1024:.2f}MB) exceeds {TELEGRAM_LIMIT_MB}MB limit. Compressing...")
                # Progressive compression attempts.
                targets_mb = [TELEGRAM_LIMIT_MB - 1, 12, 8, 5]
                for idx, target_mb in enumerate(targets_mb, start=1):
                    candidate = str(Path(video_path).parent / f"compressed_{idx}_{Path(video_path).name}")
                    temp_files.append(candidate)
                    if compress_video(video_path, candidate, target_size_mb=target_mb, min_video_kbits=100):
                        candidate_size = os.path.getsize(candidate)
                        logger.info(f"✅ Compression attempt {idx}: {candidate_size/1024/1024:.2f}MB")
                        if candidate_size <= MAX_SIZE_BYTES:
                            final_video_path = candidate
                            break

                # If still too big, fallback to short preview clip then compress.
                if os.path.getsize(final_video_path) > MAX_SIZE_BYTES:
                    preview = str(Path(video_path).parent / f"preview_{Path(video_path).name}")
                    temp_files.append(preview)
                    if create_preview_clip(video_path, preview, max_seconds=45):
                        preview_comp = str(Path(video_path).parent / f"preview_compressed_{Path(video_path).name}")
                        temp_files.append(preview_comp)
                        if compress_video(preview, preview_comp, target_size_mb=TELEGRAM_LIMIT_MB - 1, min_video_kbits=100):
                            if os.path.getsize(preview_comp) <= MAX_SIZE_BYTES:
                                final_video_path = preview_comp
                                logger.info("✅ Using compressed preview clip for Telegram approval")

                if os.path.getsize(final_video_path) > MAX_SIZE_BYTES:
                    logger.error("❌ Could not fit video to Telegram limit, sending text-only approval fallback.")
                    msg = self.bot.send_message(
                        self.chat_id,
                        f"{caption}\n\n⚠️ Preview video terlalu besar untuk Telegram API."
                        f"\nSilakan approve/reject via tombol di bawah.",
                        reply_markup=markup,
                    )
                    return msg
            
            try:
                with open(final_video_path, 'rb') as video:
                    logger.info(f"📤 Sending video to Telegram Chat {self.chat_id}...")
                    msg = self.bot.send_video(
                        self.chat_id, 
                        video, 
                        caption=caption,
                        reply_markup=markup,
                        timeout=300     # Increase timeout for upload
                    )
                    logger.info(f"✅ Video sent! Message ID: {msg.message_id}")
                    return msg
            finally:
                # Fix Bug #46: Temp File Leak (Cleanup in finally)
                for fp in temp_files:
                    if fp and os.path.exists(fp):
                        try:
                            os.remove(fp)
                            logger.debug("🧹 Cleaned up temp file")
                        except Exception as e:
                            logger.warning(f"Failed to clean up temp file: {e}")

        except Exception as e:
            logger.error(f"Failed to send video via Telegram: {e}")
            return None

    def send_message(self, text):
        """Send a plain text message to the configured chat."""
        try:
            self.bot.send_message(self.chat_id, text, parse_mode='Markdown')
            return True
        except Exception as e:
            logger.error(f"Failed to send telegram message: {e}")
            return False

    def wait_for_approval(self, message_id, job_dir=None, clip_idx=None, timeout_seconds=3600):
        """
        IPC Mode: Waits for 'clip_{idx}_decision.json' to appear in the job directory.
        This file is created by the separate 'telegram_service.py' process.
        Returns: True (Approved), False (Rejected), None (Timeout)
        """
        start_time = time.time()
        logger.info(f"⏳ Waiting for Telegram approval (File IPC Mode) | Job: {job_dir} | Clip: {clip_idx}...")

        if not job_dir or clip_idx is None:
            logger.error("❌ IPC Mode requires job_dir and clip_idx")
            return None

        decision_file = Path(job_dir) / f"clip_{clip_idx}_decision.json"
        
        while (time.time() - start_time) < timeout_seconds:
            if decision_file.exists():
                try:
                    with open(decision_file, 'r') as f:
                        data = json.load(f)
                    
                    action = data.get('action')
                    user = data.get('user')
                    logger.info(f"📩 Received IPC Decision: {action} from {user}")
                    
                    if action == 'approve':
                        return True
                    elif action == 'reject':
                        return False
                    else:
                        logger.warning(f"Unknown action in decision file: {action}")
                        return None
                        
                except Exception as e:
                    logger.error(f"Failed to read decision file: {e}")
                    time.sleep(1)
            
            time.sleep(2) # Check every 2 seconds

        logger.warning("Telegram approval timed out (IPC).")
        return None
