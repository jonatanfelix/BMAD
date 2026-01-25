import subprocess
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

def extract_audio(input_path, output_audio_path, sample_rate=16000):
    """
    Extract audio from video to WAV using FFmpeg.
    Required for Whisper (16kHz mono is recommended).
    """
    input_path = Path(input_path)
    output_audio_path = Path(output_audio_path)
    
    if output_audio_path.exists():
        logger.info(f"⏭️ Skipping audio extraction (Exists): {output_audio_path}")
        return
        
    cmd = [
        "ffmpeg", "-y",
        "-i", str(input_path),
        "-vn",          # No video
        "-acodec", "pcm_s16le", 
        "-ar", str(sample_rate), 
        "-ac", "1",     # Mono
        str(output_audio_path)
    ]
    
    logger.info(f"🔊 Extracting audio: {input_path} -> {output_audio_path}")
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        logger.info("✅ Audio extracted successfully")
    except subprocess.CalledProcessError as e:
        error_msg = e.stderr.decode() if e.stderr else "Unknown FFmpeg error"
        raise RuntimeError(f"FFmpeg audio extraction failed: {error_msg}")
