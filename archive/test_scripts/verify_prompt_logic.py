
import logging
import sys
import os
import json
from dotenv import load_dotenv

# Add current dir to path
sys.path.append(os.getcwd())
sys.path.append(os.path.dirname(os.getcwd()))

# Load env
load_dotenv(override=True)

from modules.legacy.viral_clip_detector_lightweight import ViralClipDetectorLightweight as ViralClipDetector
from modules.legacy.llm_provider import GeminiProvider
from modules.youtube_transcript import get_youtube_transcript
import yaml
from pathlib import Path

def substitute_env_vars(config):
    if isinstance(config, dict):
        return {k: substitute_env_vars(v) for k, v in config.items()}
    elif isinstance(config, list):
        return [substitute_env_vars(v) for v in config]
    elif isinstance(config, str) and config.startswith("${") and config.endswith("}"):
        return os.environ.get(config[2:-1], config)
    return config

def load_config():
    config_path = Path("config/app_config.yaml")
    if not config_path.exists():
        raise FileNotFoundError("Config file missing: config/app_config.yaml")
    
    raw_config = yaml.safe_load(config_path.read_text(encoding='utf-8'))
    return substitute_env_vars(raw_config)

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def verify_timestamps():
    video_id = "Dz9NsO9whpg"
    url = f"https://www.youtube.com/watch?v={video_id}"
    
    print(f"Verifying timestamps for {url}...")
    
    # 1. Load Config & Init Components
    config = load_config()
    print(f"DEBUG CONFIG: {json.dumps(config.get('moment_selection', {}).get('gemini', {}), indent=2)}")
    llm = GeminiProvider(config)
    print(f"DEBUG: GeminiProvider initialized with model: {llm.model.model_name}")
    detector = ViralClipDetector(config, llm)
    
    # 2. Get Transcript (Bypassing download)
    print("Fetching transcript...")
    try:
        # Use existing module which handles fallback and formating
        result = get_youtube_transcript(video_id, languages=['id', 'en'])
        if not result:
            print("Failed to get transcript (None returned)")
            return
            
        transcript_list = result.get('segments', [])
        # Format if needed? 
        # get_youtube_transcript returns list of dicts with text, start, duration
        # Our detector expects start, end, text
        formatted_segments = []
        for seg in transcript_list:
            formatted_segments.append({
                'start': seg['start'],
                'end': seg['start'] + seg.get('duration', 0),
                'text': seg['text']
            })
        print(f"Transcript fetched: {len(formatted_segments)} segments")
    except Exception as e:
        print(f"Failed to fetch transcript: {e}")
        return

    # 3. Configure Prompt for "Lenient Mode" (Testing)
    # Actually, we want to test the REAL logic, but we need at least 1 clip.
    # The prompt already has "TESTING MODE" removed? 
    # Wait, I removed "TESTING MODE" in the content!
    # So I need to ensure the video has viral content or I might get 0 clips again.
    # But the user wants to see "timestamps". Even if I get 0 clips, I might see the LLM response in logs?
    # No, I want to see the parsed candidates.
    
    # 4. Run Detection
    print("Running detection...")
    try:
        candidates = detector.find_viral_clips(formatted_segments, genre="auto", niche="auto")
    except Exception as e:
        import traceback
        print("\n\n!!! DETECTION FAILED !!!")
        print(f"Error: {e}")
        print("Traceback:")
        print(traceback.format_exc())
        return
    
    # 5. Analyze Results
    print("\n" + "="*50)
    print("VERIFICATION RESULTS")
    print("="*50)
    
    if not candidates:
        print("❌ No clips found. Check logs for rejection criteria.")
    else:
        print(f"✅ Found {len(candidates)} candidates.")
        for i, clip in enumerate(candidates):
            print(f"\nClip #{i+1}:")
            print(f"  Title: {getattr(clip, 'title', 'N/A')}")
            print(f"  Start: {clip.start_time}s")
            print(f"  End:   {clip.end_time}s")
            print(f"  Dur:   {clip.duration}s")
            print(f"  Score: {clip.scores.get('total', 0)}")
            
            if clip.start_time == 0.0 and clip.duration == 120.0:
                print("  ⚠️  WARNING: Timestamp is 0.0! Fix FAILED.")
            elif clip.start_time > 0:
                print("  ✅ SUCCESS: Timestamp is valid (non-zero).")
            else:
                print("  ❓ UNKNOWN: Start time is 0 but maybe valid?")

if __name__ == "__main__":
    verify_timestamps()
