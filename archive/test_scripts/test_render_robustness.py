import logging
import sys
from pathlib import Path

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("RoboRender")

# Add BMAD to path
root = Path(__file__).parent
sys.path.append(str(root))

from modules.renderer import render

def test_robustness():
    job_dir = root / "ui" / "runtime" / "jobs" / "job_1769759051"
    input_video = job_dir / "input.mp4"
    output_video = job_dir / "output_vertical.mp4"
    subs_path = job_dir / "input.info.json" # Dummy, not using real subs for this test or maybe I should?
    # Use actual subs if available
    real_subs = job_dir / "subs.ass" # Probably doesn't exist yet/generated dynamically?
    # Actually renderer takes an ASS file path.
    # I'll just pass None for subs to keep it simple, or create a dummy ASS.
    
    if not input_video.exists():
        logger.error(f"Input not found: {input_video}")
        return

    # 1. Simulate Corrupt Output
    logger.info("--- TEST 1: Corrupt File Deletion ---")
    if output_video.exists():
        output_video.unlink()
    output_video.touch() # Create 0 byte file
    assert output_video.exists()
    assert output_video.stat().st_size == 0
    logger.info("Created 0-byte output file.")

    # 2. Force Fallback
    logger.info("--- TEST 2: Forced Fallback (Fake NVENC -> CPU) ---")
    try:
        # We pass a non-existent encoder to force failure immediately
        # The renderer should catch this, delete the 0-byte file, and switch to libx264
        success = render(
            input_path=input_video,
            output_path=output_video,
            subs_path=None,
            framing_mode="FIT_BLUR",
            logger=logger,
            encoder="h264_nvenc_FAKE" 
        )
        
        if success and output_video.exists() and output_video.stat().st_size > 0:
             logger.info("✅ TEST PASSED: Render succeeded via fallback!")
        else:
             logger.error("❌ TEST FAILED: Render returned false or output missing.")

    except Exception as e:
        logger.error(f"❌ TEST FAILED (Exception): {e}")

if __name__ == "__main__":
    test_robustness()
