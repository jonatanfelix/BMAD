import sys
import os
import logging
from pathlib import Path
sys.path.append(str(Path(__file__).parent.parent))

from modules.ffmpeg_utils import run_ffmpeg_with_progress, get_video_duration

# Use a test logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("test_ffmpeg")

def test_get_video_duration():
    """Test getting duration of a generated video"""
    test_file = "test_duration.mp4"
    try:
        # Generate 2s video
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=2:size=1280x720:rate=30",
            "-c:v", "libx264", "-t", "2",
            test_file
        ]
        import subprocess
        subprocess.run(cmd, check=True, stderr=subprocess.DEVNULL)
        
        duration = get_video_duration(test_file)
        print(f"Measured Duration: {duration}")
        assert 1.9 <= duration <= 2.1
        
    finally:
        if os.path.exists(test_file):
            os.remove(test_file)

def test_progress_callback():
    """Test that progress callback is invoked"""
    test_file = "test_progress.mp4"
    progress_values = []
    
    try:
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=5:size=1280x720:rate=30",
            "-c:v", "libx264", "-t", "5",
            test_file
        ]
        
        run_ffmpeg_with_progress(
            cmd,
            expected_duration=5.0,
            progress_callback=lambda p: progress_values.append(p),
            logger_instance=logger
        )
        
        print(f"Progress values captured: {len(progress_values)}")
        print(f"Max progress: {max(progress_values) if progress_values else 0}")
        
        assert len(progress_values) > 0
        assert max(progress_values) >= 95  # Should reach near 100%
        
    finally:
        if os.path.exists(test_file):
            os.remove(test_file)

if __name__ == "__main__":
    test_get_video_duration()
    test_progress_callback()
    print("✅ All tests passed!")
