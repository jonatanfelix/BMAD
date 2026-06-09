import sys
import json
from pathlib import Path
import logging

# Setup paths - Ensure we are in BMAD root
sys.path.append(str(Path.cwd()))

# Import internal modules
try:
    from modules.subtitle_generator import SubtitleGenerator
    from modules.renderer import render
except ImportError as e:
    print(f"Import Error: {e}")
    sys.exit(1)

# Setup Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ManualTest")

# Configs - target the existing failed job
JOB_DIR = Path(r"c:\Users\jonatan\Downloads\autoclip.up\BMAD\BMAD\runtime\jobs\job_1769868999")
FULL_TRANSCRIPT = JOB_DIR / "transcript_full.json"
CLIP_OUTPUT = JOB_DIR / "output_vertical_1.mp4"
CLIP_TRANSCRIPT = JOB_DIR / "transcript_clip_1.json"
CLIP_SUBTITLE = JOB_DIR / "subtitles_1.ass"
INPUT_CLIPPED = JOB_DIR / "input_clipped_1.mp4"

# Clip Data (From Log: 600.0-630.0s)
CLIP_START = 600.0
CLIP_END = 630.0

def test_splicing():
    logger.info(f"Checking Full Transcript: {FULL_TRANSCRIPT}")
    if not FULL_TRANSCRIPT.exists():
        logger.error("Full transcript not found!")
        return False

    full_data = json.loads(FULL_TRANSCRIPT.read_text(encoding='utf-8'))
    segments_source = full_data.get('segments', [])
    
    logger.info(f"Slicing {len(segments_source)} segments for range {CLIP_START}-{CLIP_END}s")
    
    clip_segments = []
    for seg in segments_source:
        seg_start = seg.get('start', 0)
        seg_end = seg.get('end', seg_start + seg.get('duration', 0))
        
        # Check intersection
        if seg_end > CLIP_START and seg_start < CLIP_END:
            new_seg = seg.copy()
            new_seg['start'] = max(0, seg_start - CLIP_START)
            new_seg['end'] = min(CLIP_END - CLIP_START, seg_end - CLIP_START)
            
            # Simple validation
            if new_seg['end'] - new_seg['start'] > 0.1:
                clip_segments.append(new_seg)
            
    clip_data_out = {"segments": clip_segments, "language": "id"}
    CLIP_TRANSCRIPT.write_text(json.dumps(clip_data_out, indent=2), encoding='utf-8')
    logger.info(f"✅ Splicing Done. {len(clip_segments)} segments saved to {CLIP_TRANSCRIPT.name}")
    return True

def test_subtitles():
    logger.info("Testing Subtitle Generation...")
    if not CLIP_TRANSCRIPT.exists():
        logger.error("Clip transcript missing")
        return False
        
    mock_config = {
        "settings": {
            "subtitle_generation": {
                "enabled": True,
                "style": "colorful"
            }
        }
    }
    
    gen = SubtitleGenerator(mock_config)
    gen.generate(str(CLIP_TRANSCRIPT), str(CLIP_SUBTITLE)) 
    logger.info(f"✅ Subtitles Generated: {CLIP_SUBTITLE.name}")
    return True

def test_render():
    logger.info("Testing Rendering...")
    if not INPUT_CLIPPED.exists():
        logger.error(f"Input video missing: {INPUT_CLIPPED}")
        return False

    # Mock config
    render(
        input_path=str(INPUT_CLIPPED),
        output_path=str(CLIP_OUTPUT),
        subs_path=str(CLIP_SUBTITLE),
        framing_mode="FIT_BLUR",
        logger=logger
    )
    if CLIP_OUTPUT.exists():
        logger.info(f"✅ Render Complete: {CLIP_OUTPUT}")
        return True
    else:
        logger.error("Render failed, output file not created.")
        return False

if __name__ == "__main__":
    try:
        if test_splicing():
            if test_subtitles():
                test_render()
    except Exception as e:
        logger.error(f"FAILED: {e}")
        import traceback
        traceback.print_exc()
