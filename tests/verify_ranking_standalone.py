import sys
import json
import logging
from pathlib import Path
import time

# Add project root
sys.path.append(str(Path.cwd()))

from modules.legacy.moment_selector import LocalPreFilter
from modules.legacy.llm_provider import LocalProvider, get_provider

# Setup logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger("verify_standalone")

def run_verification():
    print("--- 🔬 Standalone Viral Scoring Verification ---")
    
    # Path to existing job data (using the one that crashed)
    job_id = "job_1769449088"
    job_dir = Path(f"runtime/jobs/{job_id}")
    
    if not job_dir.exists():
        print(f"❌ Job dir {job_dir} not found. Run E2E test first.")
        return

    print(f"📂 Using Job Dir: {job_dir}")
    
    # 1. Load Data
    audio_path = job_dir / "audio_full.wav"
    transcript_path = job_dir / "transcript_full.json"
    
    if not transcript_path.exists():
         print("❌ Transcript not found.")
         return
         
    print("📄 Loading transcript...")
    transcript_data = json.loads(transcript_path.read_text(encoding='utf-8'))
    
    all_words = []
    if "segments" in transcript_data:
        for seg in transcript_data["segments"]:
            all_words.extend(seg.get("words", []))
    print(f"   Found {len(all_words)} words")

    # 2. Local Pre-Filter
    print("\n--- 1️⃣ Testing Local Pre-Filter ---")
    config = {
        "segment_length_sec": 30,
        "loudness_weight": 0.3,
        "density_weight": 0.3,
        "pause_coherence_weight": 0.25,
        "pace_variance_weight": 0.15,
        "min_duration": 10
    }
    
    prefilter = LocalPreFilter(config, logger=logger)
    
    print("   Running prefilter()...")
    candidates = prefilter.prefilter(audio_path, all_words)
    print(f"   ✅ Generated {len(candidates)} candidates")
    
    if len(candidates) > 0:
        print(f"   Top Candidate: Score={candidates[0]['score']:.2f}, Duration={candidates[0]['end']-candidates[0]['start']:.1f}s")
        print(f"   Transcript: {candidates[0]['transcript'][:50]}...")

    # 3. AI Ranking (LocalProvider)
    print("\n--- 2️⃣ Testing AI Ranking (LocalProvider) ---")
    
    # Test via Factory
    print("   Instantiating provider via get_provider...")
    settings = {"moment_selection": {"provider": "local"}}
    try:
        provider = get_provider(settings)
        print(f"   ✅ Provider class: {provider.__class__.__name__}")
        
        print("   Ranking moments...")
        ranked_moments = provider.get_ranked_moments(candidates, settings)
        print(f"   ✅ Ranked {len(ranked_moments)} moments")
        
        if ranked_moments:
            top = ranked_moments[0]
            print(f"   🏆 WINNER: Score {top['score']}")
            print(f"   Reason: {top.get('reason')}")
            
            # Save artifact
            out_file = job_dir / "moments_verified.json"
            out_file.write_text(json.dumps(ranked_moments, indent=2), encoding='utf-8')
            print(f"\n✅ SUCCESS: Saved to {out_file}")

            # 4. Generate Clip (Render)
            print("\n--- 3️⃣ Testing Clip Generation & Render ---")
            
            # Imports
            try:
                from modules.multi_clip_generator import generate_multi_clips
                from modules.renderer import render
                # from modules.subtitle_generator import SubtitleGenerator # Skip subs for now to reduce complexity
            except ImportError as e:
                print(f"❌ Feature Import Failed: {e}")
                return

            print("   Cutting video clip...")
            input_video = job_dir / "input.mp4"
            if not input_video.exists():
                print("❌ Input video missing!")
                return
                
            # Mock logger
            class MockLogger:
                def info(self, msg): print(f"   [INFO] {msg}")
                def warning(self, msg): print(f"   [WARN] {msg}")
                def error(self, msg): print(f"   [ERROR] {msg}")

            # Run Multi-Clip Generator
            extracted_clips = generate_multi_clips(
                job_dir=job_dir,
                ranked_moments=ranked_moments,
                clips_per_video=1,
                video_path=input_video,
                logger=MockLogger()
            )
            
            if not extracted_clips:
                print("❌ No clips extracted!")
                return
                
            clip_data = extracted_clips[0]
            clip_path = Path(clip_data['clipped_path'])
            print(f"   ✅ Clip cut: {clip_path}")
            
            # Render
            output_video = job_dir / "output_test_verified.mp4"
            print(f"   Rendering to {output_video}...")
            
            # Simple framing
            try:
                render(
                    input_path=clip_path,
                    output_path=output_video,
                    subs_path=None, # Verified without subs first
                    framing_mode="FIT_BLUR", 
                    logger=MockLogger()
                )
                
                if output_video.exists():
                    print(f"\n✅✅✅ VIDEO GENERATED SUCESSFULLY: {output_video}")
                    print(f"Size: {output_video.stat().st_size / 1024 / 1024:.2f} MB")
                else:
                    print("❌ Render reported success but file missing.")
                    
            except Exception as e:
                print(f"❌ Render failed: {e}")
                import traceback
                traceback.print_exc()

                
    except Exception as e:
        print(f"❌ Ranking Failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    run_verification()

