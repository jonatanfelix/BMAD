import yt_dlp
import json
import logging
from pathlib import Path
from .utils import StateManager

# Get logger for this module
module_logger = logging.getLogger(__name__)

def download_video(url, output_dir, max_retries=3, job_logger=None):
    """
    Download video + metadata JSON. Idempotent with retry logic.
    
    Args:
        url (str): YouTube URL
        output_dir (Path|str): Destination directory
        max_retries (int): Number of retries on failure
        job_logger (logging.Logger): Specific logger to use (output to job.log)
    
    Returns:
        dict: Parsed INFO JSON content
    """
    # Use provided job_logger, or fall back to module logger
    logger = job_logger if job_logger else module_logger

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    video_path = output_dir / "input.mp4"
    info_path = output_dir / "info.json"
    
    # Idempotency: Check if files already exist
    if video_path.exists() and info_path.exists():
        logger.info(f"⏭️ Skipping download (Files exist): {video_path}")
        try:
            return json.loads(info_path.read_text(encoding='utf-8'))
        except Exception:
             logger.warning("Existing info.json invalid, re-downloading...")
    
    
    # Progress hook to log download percentage
    def progress_hook(d):
        if d['status'] == 'downloading':
            # Log every ~10% or so (check _percent_str)
            p = d.get('_percent_str', '0%').replace('%','')
            try:
                val = float(p)
                # Log only on integer boundaries divisible by 10 to reduce noise
                if int(val) % 10 == 0 and int(val) > 0:
                    # Avoid duplicate logs (simple check could be last logged val)
                    # For now just log, our FileHandler handles it
                     logger.info(f"⬇️ Downloading: {d['_percent_str']} of {d.get('_total_bytes_str', 'Unknown')}")
            except: pass

    # Redirect yt-dlp logs to our standard logger
    class MyLogger:
        def debug(self, msg):
            if not msg.startswith('[debug] '):
                # logger.debug(msg) # Too verbose for general use
                pass
        def info(self, msg):
            pass # We rely on hooks for cleaner info
        def warning(self, msg):
            logger.warning(msg)
        def error(self, msg):
            logger.error(msg)
    
    ydl_opts = {
        'format': 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]',
        'outtmpl': str(video_path).replace(".mp4", ""),
        'writeinfojson': True,
        'quiet': True,
        'no_warnings': True,
        'logger': MyLogger(),
        'progress_hooks': [progress_hook],
        # Browser cookies are often needed for stable download
        # 'cookies_from_browser': 'firefox', 
    }
    
    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"⬇️ Downloading (Attempt {attempt}/{max_retries}): {url}")
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
            
            # Rename generated info json
            # yt-dlp generates [filename].info.json
            generated_info = Path(str(video_path).replace(".mp4", ".info.json"))
            if generated_info.exists():
                generated_info.replace(info_path)
            
            # Additional validation
            if not video_path.exists():
                raise FileNotFoundError(f"Video file missing after download: {video_path}")
            if not info_path.exists():
                raise FileNotFoundError(f"Info JSON missing after download: {info_path}")
            
            logger.info(f"✅ Download success: {video_path}")
            return json.loads(info_path.read_text(encoding='utf-8'))
        
        except Exception as e:
            last_error = e
            logger.warning(f"⚠️ Download failed (Attempt {attempt}): {str(e)}")
            if attempt < max_retries:
                continue
    
    raise Exception(f"Failed to download after {max_retries} attempts. Last error: {str(last_error)}")
