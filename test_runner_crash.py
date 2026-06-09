import json
from pathlib import Path
import traceback
import sys

# Mocks
class JobStore:
    def update_stage(self, stage, status, result=None): pass
    def load(self): return {"stages": {}, "status": "PENDING"}

estado = JobStore()
job_dir = Path("runtime/jobs/real_video_test")
moments_path = job_dir / "moments.json"

try:
    print("DEBUG-TRACE: PARSING MOMENTS...", flush=True)
    moments_json = json.loads(moments_path.read_text(encoding='utf-8'))
    moments_data = moments_json.get('moments', []) if isinstance(moments_json, dict) else moments_json
    print(f"Loaded {len(moments_data)} moments vs json keys: {moments_json.keys()}")

    ranked_moments = []
    for m in moments_data:
        ranked_moments.append({
            'start': m['start'],
            'end': m['end'],
            'score': float(m['score']) * 100,
            'reason': f"V2 Score: {m['score']}",
            'transcript': m.get('text', ''),
            'clip_id': m['index']
        })
    print("DEBUG-TRACE: MOMENTS PARSED SUCCESSFULLY", flush=True)

    # Let's see if generate_multi_clips works in memory exactly as called in runner.py
    from modules.multi_clip_generator import generate_multi_clips
    print("Calling generate_multi_clips...")
    import logging
    logger = logging.getLogger("test")
    extracted_clips = generate_multi_clips(
        job_dir=job_dir,
        ranked_moments=ranked_moments,
        clips_per_video=5,
        video_path=job_dir/"input.mp4",
        logger=logger
    )
    print(f"Got {len(extracted_clips)} extracted clips back")

except Exception as e:
    print("\n--- CAUGHT EXCEPTION ---")
    traceback.print_exc()
    sys.exit(1)
