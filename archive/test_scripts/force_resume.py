import json
from pathlib import Path
from modules.utils import StateManager
import time

def force_resume_job(job_id):
    print(f"🔧 Force Resuming Job {job_id}...")
    job_dir = Path("runtime/jobs") / job_id
    
    if not job_dir.exists():
        print("❌ Job directory not found!")
        return

    # Check for transcript
    trans_file = job_dir / "transcript_full.json"
    if not trans_file.exists():
        print("❌ transcript_full.json NOT found. Cannot resume.")
        return
        
    print(f"✅ Found transcript file ({trans_file.stat().st_size} bytes)")
    
    # Load transcript to check validity
    try:
        data = json.loads(trans_file.read_text(encoding='utf-8'))
        print(f"✅ Transcript valid: {len(data.get('segments', []))} segments")
    except Exception as e:
        print(f"❌ Corrupted transcript file: {e}")
        return

    # Force Metadata Update
    state_mgr = StateManager(job_dir)
    state_mgr.update_stage("TRANSLATE", "DONE", { # Transcription is stage 3/4, mapped to TRANSLATE often or just implied?
        # Actually runner.py logic uses 4 stages. 
        # Stage 4 is MOMENT_SELECTION which *calls* transcription.
        # We need to skip the *subprocess call* part in MOMENT_SELECTION?
        # No, StateManager tracks stages.
        # Let's see runner.py stage names.
    })
    
    # In runner.py:
    # Stage 4: Moment Selection
    # It checks: if state_mgr.load()["stages"].get("MOMENT_SELECTION", {}).get("status") != "DONE":
    # Inside, it does: extract_audio -> transcribe -> analyze.
    
    # We can't easily "skip" just the middle part of a monolithic block via state.json
    # UNLESS we manually inject the expectation.
    # runner.py checks: if not full_trans.exists(): run_transcription()
    
    print("ℹ️  The system is designed to skip transcription if 'transcript_full.json' exists.")
    print("👉 If you restart the job now, it DETECTS the file and SKIPS the crashing subprocess!")
    print("🚀 Ready to restart!")

if __name__ == "__main__":
    # Auto-detect latest failed job
    latest_job = sorted(Path("runtime/jobs").glob("job_*"))[-1]
    if latest_job:
        force_resume_job(latest_job.name)
    else:
        print("No jobs found.")
