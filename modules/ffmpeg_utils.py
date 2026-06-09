"""FFmpeg utilities for progress tracking"""
import subprocess
import re
import logging
import json
import shutil

logger = logging.getLogger(__name__)

def get_video_duration(file_path: str) -> float:
    """Get video duration in seconds using ffprobe"""
    try:
        cmd = [
            "ffprobe", 
            "-v", "error", 
            "-show_entries", "format=duration", 
            "-of", "default=noprint_wrappers=1:nokey=1", 
            file_path
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return float(result.stdout.strip())
    except Exception as e:
        logger.warning(f"Failed to get duration for {file_path}: {e}")
        return 0.0

def run_ffmpeg_with_progress(
    cmd: list,
    expected_duration: float,
    progress_callback=None,
    logger_instance=None,
    job_dir=None
):
    """
    Run FFmpeg command with real-time progress tracking
    """
    log = logger_instance or logger
    from .utils import check_cancel
    
    # Add progress output... (rest unchanged)
    if "-progress" not in cmd:
        cmd.insert(1, "-progress")
        cmd.insert(2, "pipe:1")
        
    process = None
    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True,
            encoding='utf-8',
            errors='replace' 
        )
        
        last_progress = -1
        last_lines = []
        
        while True:
            # Check for cancellation signal
            if job_dir:
                try:
                    check_cancel(job_dir)
                except Exception as e:
                    # Kill process immediately if cancelled
                    log.warning(f"🛑 Cancellation detected! Killing FFmpeg PID {process.pid}")
                    process.kill()
                    raise e

            line = process.stdout.readline()
            if not line and process.poll() is not None:
                break
            
            if not line:
                continue
                
            last_lines.append(line)
            if len(last_lines) > 50:
                last_lines.pop(0)
                
            # Parse progress
            key, sep, value = line.partition('=')
            if key.strip() == 'out_time_ms':
                try:
                    time_ms = int(value.strip())
                    current_sec = time_ms / 1_000_000
                    
                    # Fix Bug #39: Division by Zero
                    if expected_duration > 0:
                        progress = min((current_sec / expected_duration) * 100.0, 100.0)
                    else:
                        progress = 0
                        
                    # Only update if changed by at least 1%
                    if int(progress) != int(last_progress):
                        last_progress = progress
                        if progress_callback:
                            progress_callback(progress)
                        else:
                            if int(progress) % 10 == 0:
                                log.info(f"   Progress: {progress:.0f}%")
                except ValueError:
                    pass
                    
        process.wait()
        
        if process.returncode != 0:
            log.error(f"FFmpeg failed with return code {process.returncode}")
            error_details = "".join(last_lines)
            if error_details:
                 log.error(f"FFmpeg Error Output:\n{error_details}")
            raise subprocess.CalledProcessError(process.returncode, cmd, output=error_details)
            
        return process

    finally:
        # Fix Bug #36: Subprocess Pipe Leak
        if process and process.stdout:
            try:
                process.stdout.close()
            except: pass
