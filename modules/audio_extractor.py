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
    
    from .ffmpeg_utils import run_ffmpeg_with_progress, get_video_duration

    try:
        # Get duration for progress metric
        duration = get_video_duration(str(input_path))
        
        run_ffmpeg_with_progress(
            cmd,
            expected_duration=duration,
            progress_callback=lambda p: logger.info(f"   Extracting: {p:.0f}%"),
            logger_instance=logger
        )
        logger.info("✅ Audio extracted successfully")
    except subprocess.CalledProcessError as e:
        # Error is already logged by run_ffmpeg_with_progress but we re-raise for caller handling
        raise RuntimeError(f"FFmpeg audio extraction failed: {e.output}")
