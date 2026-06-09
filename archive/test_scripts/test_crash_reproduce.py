"""Test script to reproduce the exact crash scenario"""
import sys
from pathlib import Path
import json

# Mimic runner.py imports
sys.path.append(str(Path(__file__).parent))

from modules.legacy.moment_selector import LocalPreFilter
from modules.utils import setup_logger

# Setup
job_dir = Path("runtime/jobs/job_1769406379")
logger = setup_logger("test_crash", job_dir / "test.log")

# Load transcript (same as runner.py does)
full_trans = job_dir / "transcript_full.json"
transcript_data = json.loads(full_trans.read_text(encoding='utf-8'))

# Extract words
all_words = []
if "segments" in transcript_data:
    for seg in transcript_data["segments"]:
        all_words.extend(seg.get("words", []))

logger.info(f"Found {len(all_words)} words")

# Create LocalPreFilter (this is where crash might happen)
moment_cfg = {"prefilter": {}}
try:
    logger.info("Creating LocalPreFilter...")
    prefilter = LocalPreFilter(moment_cfg.get("prefilter", {}), logger=logger)
    logger.info("LocalPreFilter created OK")
    
    # Call prefilter
    full_audio = job_dir / "audio_full.wav"
    logger.info(f"Calling prefilter.prefilter({full_audio}, {len(all_words)} words)...")
    candidates = prefilter.prefilter(str(full_audio), all_words)
    logger.info(f"Generated {len(candidates)} candidates")
    
except Exception as e:
    logger.error(f"CRASH: {e}")
    import traceback
    logger.error(traceback.format_exc())
    raise
