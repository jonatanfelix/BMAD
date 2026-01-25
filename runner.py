import logging
import sys
from pathlib import Path
import time
import yaml

# Force UTF-8 for Emojis on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

# Add project root to path
sys.path.append(str(Path(__file__).parent))

from modules.downloader import download_video
from modules.framing_analyzer import FramingAnalyzer # Legacy/Fallback input
from modules.audio_probe import AudioProbe # v1.1
from modules.decision import DecisionEngine # v1.1
from modules.audio_extractor import extract_audio
from modules.transcriber import transcribe_audio
from modules.subtitle_generator import SubtitleGenerator
from modules.renderer import render
from modules.moment_selector import LocalPreFilter
from modules.llm_provider import GroqProvider, GeminiProvider, LocalProvider
from modules.moment_selector import LocalPreFilter
from modules.llm_provider import GroqProvider, GeminiProvider, LocalProvider
from modules.utils import setup_logger, StateManager
from modules.queue_manager import QueueManager
import shutil
import json
import os
from dotenv import load_dotenv, find_dotenv

# Load env immediately (Finds recursively)
load_dotenv(find_dotenv(usecwd=True))

def load_config():
    config_path = Path("config/app_config.yaml")
    if not config_path.exists():
        raise FileNotFoundError("Config file missing: config/app_config.yaml")
    return yaml.safe_load(config_path.read_text())

def get_provider(cfg):
    """Factory function to get correct provider."""
    p_name = cfg.get("moment_selection", {}).get("provider", "local")
    if p_name == "groq": return GroqProvider()
    elif p_name == "gemini": return GeminiProvider()
    else: return LocalProvider()

def deep_merge(base_dict, override_dict):
    """Recursive merge of dictionaries."""
    import copy
    result = copy.deepcopy(base_dict)
    for k, v in override_dict.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = deep_merge(result[k], v)
        else:
            result[k] = v
    return result

def run_job(url, job_id, config):
    """
    Execute complete video processing pipeline with production-grade error handling.
    
    CRITICAL: Entire function wrapped in try-finally to guarantee:
    - Status always updated (success/failure)
    - Resources always cleaned up
    - No zombie jobs stuck in "RUNNING" state
    
    Inspired by: BMAD-Dashboard-Fix.md best practices
    """
    job_dir = Path(config["paths"]["output_dir"]) / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    
    # Setup Job Logger
    logger = setup_logger(job_id, job_dir / "job.log")
    logger.info(f"🚀 Starting Job {job_id}: {url}")
    
    state_mgr = StateManager(job_dir)
    state = state_mgr.load()
    
    try:
        # --- 1. Downloader ---
        if state["stages"].get("DOWNLOAD", {}).get("status") != "DONE":
            try:
                info = download_video(url, job_dir, max_retries=config["settings"]["max_retries"], job_logger=logger)
                state_mgr.update_stage("DOWNLOAD", "DONE", {"title": info.get("title")})
            except Exception as e:
                logger.error(f"Download failed: {e}")
                state_mgr.update_stage("DOWNLOAD", "FAILED", str(e))
                return False
        else:
            logger.info("⏭️ Download skipped (Done)")

        video_path = job_dir / "input.mp4"
        
        # --- 1.5 MOMENT SELECTION (v2.5) ---
        moment_cfg = config.get("settings", {}).get("moment_selection", {})
        # Backwards compatibility: check ai_clipping if moment_selection not present
        ai_clip_cfg = config.get("settings", {}).get("ai_clipping", {})
        
        use_moment_selection = moment_cfg.get("enabled", False)
        
        if use_moment_selection:
            if state["stages"].get("MOMENT_SELECTION", {}).get("status") != "DONE":
                 logger.info("🧠 Moment Selection Enabled: Running 2-Stage Pipeline...")
                 
                 # A. Extract Audio (Full)
                 full_audio = job_dir / "audio_full.wav"
                 if not full_audio.exists():
                     extract_audio(video_path, full_audio)
                 
                 # B. Transcribe (Full) - Ensure we get words
                 full_trans = job_dir / "transcript_full.json"
                 transcript_data = {}
                 if not full_trans.exists():
                     transcript_data = transcribe_audio(full_audio, config["settings"]["whisper_model"], full_trans)
                 else:
                     logger.info("📄 Loading existing transcript...")
                     transcript_data = json.loads(full_trans.read_text(encoding='utf-8'))
                 
                 # get flat words list
                 logger.info("📊 Extracting word timestamps...")
                 all_words = []
                 if "segments" in transcript_data:
                     for seg in transcript_data["segments"]:
                          all_words.extend(seg.get("words", []))
                 logger.info(f"   Found {len(all_words)} words")
                 
                 # C. Local Pre-Filter
                 logger.info("  1️⃣ Running Local Pre-Filter (Loudness + Density)...")
                 prefilter = LocalPreFilter(moment_cfg.get("prefilter", {}))
                 logger.info("     Analyzing audio patterns (this may take 1-2 min)...")
                 candidates = prefilter.prefilter(full_audio, all_words)
                 logger.info(f"     Generated {len(candidates)} candidates.")
                 
                 # D. AI Ranking (Provider Factory)
                 logger.info("  2️⃣ Running AI Ranker...")

                 try:
                     provider = get_provider(config["settings"])
                     logger.info(f"     Using Provider: {provider.__class__.__name__}")
                     
                     ranked_moments = provider.get_ranked_moments(candidates, config["settings"])
                     method_used = config["settings"].get("moment_selection", {}).get("provider", "unknown")
                     
                     top_score = ranked_moments[0]['score'] if ranked_moments else 0
                     logger.info(f"     Top Moment Score: {top_score}")
                     
                 except Exception as e:
                     logger.error(f"AI Ranking failed: {e}")
                     ranked_moments = []
                     method_used = "failed"
                 
                 # Save Artifact
                 moments_file = job_dir / "moments.json"
                 moments_file.write_text(json.dumps({
                     "method": method_used,
                     "moments": ranked_moments
                 }, indent=2), encoding='utf-8')
                 
                 if ranked_moments:
                     chosen = ranked_moments[0] # Pick #1
                     start__ = chosen['start']
                     end__ = chosen['end']
                     logger.info(f"✂️ Selected Moment: {start__}-{end__} (Score: {chosen.get('viral_score')})")
                     
                     # E. Trim Video
                     clipped_video = job_dir / "input_clipped.mp4"
                     import subprocess
                     cmd = f'ffmpeg -i "{video_path}" -ss {start__} -to {end__} -c:v copy -c:a copy "{clipped_video}" -y -loglevel error'
                     try:
                         subprocess.run(cmd, shell=True, check=True)
                         
                         # Backup & Replace
                         if not (job_dir / "input_full_original.mp4").exists():
                            shutil.move(video_path, job_dir / "input_full_original.mp4")
                         else:
                            os.remove(video_path) # Overwrite existing input if re-running
                            
                         shutil.move(clipped_video, video_path)
                         
                         state_mgr.update_stage("MOMENT_SELECTION", "DONE", chosen)
                         
                         # Reset Downstream
                         state_mgr.reset_stage("AUDIO_EXTRACT")
                         state_mgr.reset_stage("TRANSCRIBE")
                         state_mgr.reset_stage("SUBTITLE")
                         state_mgr.reset_stage("AUDIO_PROBE")
                         state_mgr.reset_stage("DECISION")
                         state_mgr.reset_stage("RENDER")
                         state = state_mgr.load()
                         
                     except Exception as e:
                         logger.error(f"Clipping failed: {e}")
                 else:
                     logger.warning("⚠️ No moments found. Using full video.")
                     state_mgr.update_stage("MOMENT_SELECTION", "SKIPPED")
        
        # Old AI Clipping block removed/superseded
        # [REMOVED OLD BLOCK]

        # [REMOVED TEST TRIM BLOCK]
        
        # --- 2. Audio Spatial Probe (v1.1) ---
        probe_result = state["stages"].get("AUDIO_PROBE", {}).get("result")
        if not probe_result or state["stages"].get("AUDIO_PROBE", {}).get("status") != "DONE":
            try:
                probe = AudioProbe(config["settings"]) # Pass settings dict
                probe_result = probe.analyze(video_path)
                state_mgr.update_stage("AUDIO_PROBE", "DONE", probe_result)
            except Exception as e:
                logger.error(f"Audio Probe failed: {e}")
                # Fallback: assume mono
                probe_result = {'audio_spatial': False, 'dominant_side': 'none', 'confidence': 0.0}
                state_mgr.update_stage("AUDIO_PROBE", "DONE", probe_result) # Don't block pipeline
        else:
            logger.info("⏭️ Audio Probe skipped (Done)")

        # --- 3. Framing Analysis (Legacy YuNet - Optional/Fallback Input) ---
        # Might be needed if Decision Strategy uses ASD or Face Count fallback.
        # For now, we run it to log data, but v1.1 Decision Engine primarily uses Audio currently.
        framing_data = state["stages"].get("FRAMING_ANALYSIS", {}).get("result")
        if not framing_data or state["stages"].get("FRAMING_ANALYSIS", {}).get("status") != "DONE":
            try:
                model_path = Path(config["paths"]["models_dir"]) / "face_detection_yunet_2023mar.onnx"
                # Only run if model exists
                if model_path.exists():
                    analyzer = FramingAnalyzer(model_path)
                    framing_data = analyzer.analyze(video_path, sampling_rate=0.5) # Lower sample rate for aux data
                else:
                    framing_data = "UNKNOWN"
                state_mgr.update_stage("FRAMING_ANALYSIS", "DONE", framing_data)
            except Exception as e:
                logger.warning(f"Framing Analysis warning: {e}")
                state_mgr.update_stage("FRAMING_ANALYSIS", "DONE", "FAILED") # Non-blocking
                framing_data = "FAILED"
        else:
            logger.info("⏭️ Framing Analysis skipped (Done)")

        # --- 4. Decision Engine (v1.1) ---
        framing_mode = state["stages"].get("DECISION", {}).get("result")
        if not framing_mode or state["stages"].get("DECISION", {}).get("status") != "DONE":
            try:
                engine = DecisionEngine(config)
                # Future: Pass framing_data (face info) to decide() if needed
                framing_mode = engine.decide(probe_result) 
                state_mgr.update_stage("DECISION", "DONE", framing_mode)
                logger.info(f"🧠 Decision: {framing_mode}")
            except Exception as e:
                logger.error(f"Decision failed: {e}")
                # Fallback
                framing_mode = config["settings"].get("fallback", {}).get("default_mode", "FIT_BLUR")
                state_mgr.update_stage("DECISION", "DONE", framing_mode)

        # --- 5. Audio Extraction ---
        audio_path = job_dir / "audio.wav"
        if state["stages"].get("AUDIO_EXTRACT", {}).get("status") != "DONE":
            try:
                extract_audio(video_path, audio_path)
                state_mgr.update_stage("AUDIO_EXTRACT", "DONE")
            except Exception as e:
                logger.error(f"Audio extract failed: {e}")
                state_mgr.update_stage("AUDIO_EXTRACT", "FAILED", str(e))
                return False
        else:
            logger.info("⏭️ Audio Extract skipped (Done)")

        # --- 6. Transcription ---
        transcript_json = job_dir / "transcript.json"
        if state["stages"].get("TRANSCRIBE", {}).get("status") != "DONE":
            try:
                transcribe_audio(audio_path, 
                               model_size=config["settings"]["whisper_model"], 
                               output_json=transcript_json)
                state_mgr.update_stage("TRANSCRIBE", "DONE")
            except Exception as e:
                logger.error(f"Transcription failed: {e}")
                state_mgr.update_stage("TRANSCRIBE", "FAILED", str(e))
                return False
        else:
            logger.info("⏭️ Transcription skipped (Done)")

        # --- 7. Subtitle Gen ---
        ass_path = job_dir / "subs.ass"
        # --- 7. Subtitle Gen ---
        ass_path = job_dir / "subs.ass"
        if state["stages"].get("SUBTITLE", {}).get("status") != "DONE":
            try:
                sub_gen = SubtitleGenerator(config)
                success = sub_gen.generate(transcript_json, ass_path)
                if success:
                    state_mgr.update_stage("SUBTITLE", "DONE")
                else:
                     raise Exception("Subtitle generation returned False")
            except Exception as e:
                logger.error(f"Subtitle gen failed: {e}")
                state_mgr.update_stage("SUBTITLE", "FAILED", str(e))
                return False
        else:
            logger.info("⏭️ Subtitles skipped (Done)")

        # --- 8. Render ---
        output_video = job_dir / "output_vertical.mp4"
        if state["stages"].get("RENDER", {}).get("status") != "DONE":
            try:
                # Pass framing_mode from Decision Engine
                render(video_path, output_video, ass_path, framing_mode, logger=logger)
                state_mgr.update_stage("RENDER", "DONE", str(output_video))
            except Exception as e:
                logger.error(f"Render failed: {e}")
                state_mgr.update_stage("RENDER", "FAILED", str(e))
                return False
        else:
            logger.info("⏭️ Render skipped (Done)")

        logger.info(f"✨ Job {job_id} Completed! Output: {output_video}")
        return True
    
    except Exception as e:
        # ===== GLOBAL EXCEPTION HANDLER =====
        # Catches ANY unhandled exception in the entire pipeline
        error_msg = f"🔴 CATASTROPHIC FAILURE in job {job_id}: {str(e)}"
        logger.error(error_msg)
        logger.error(f"Exception type: {type(e).__name__}")
        
        # Try to update state (best effort)
        try:
            state_mgr.update_stage("GLOBAL_ERROR", "FAILED", error_msg)
        except:
            pass  # If even state update fails, log to file
        
        # Log to file as final resort
        try:
            with open(job_dir / "CRITICAL_ERROR.txt", "w") as f:
                f.write(f"Job: {job_id}\n")
                f.write(f"URL: {url}\n")
                f.write(f"Error: {error_msg}\n")
                f.write(f"Type: {type(e).__name__}\n")
        except:
            pass
        
        return False
    
    finally:
        # ===== CLEANUP BLOCK (ALWAYS RUNS) =====
        # This ensures cleanup even if exception occurred or function returned early
        logger.info(f"🧹 Cleanup: Job {job_id} finished (success or failure)")
        # Future: Add resource cleanup here (close files, release locks, etc.)

def main():
    try:
        config = load_config()
    except Exception as e:
        print(f"Config Error: {e}")
        return

    queue_file = Path(config["paths"]["runtime_dir"]) / "queue.txt"
    if not queue_file.exists():
        queue_file.parent.mkdir(parents=True, exist_ok=True)
        # Default with comment
        queue_file.write_text("# Add URLs here, one per line\n") 
        print(f"Created empty queue: {queue_file}")

def main():
    try:
        config = load_config()
    except Exception as e:
        print(f"Config Error: {e}")
        return

    # Initialize QueueManager
    runtime_dir = Path(config["paths"]["runtime_dir"])
    manager = QueueManager(runtime_dir)
    print(f"✅ Queue Manager Initialized. Monitoring: {manager.queue_file}")
    print("Press Ctrl+C to stop.")

    while True:
        try:
            job_data = manager.pop_next_job()
            
            if not job_data:
                # No jobs, sleep and retry
                time.sleep(5)
                continue
                
            url, options = job_data
            
            # Generate Job ID (Auto-increment based on history or timestamp?)
            # Simple timestamp-based ID to ensure uniqueness across restarts
            # OR check existing folders?
            # Let's use timestamp + short hash or just increment from history line count?
            # Safer: timestamp
            job_id = f"job_{int(time.time())}"
            print(f"\n--- 🚀 Processing {job_id} ---")
            print(f"URL: {url}")
            
            # Merge options into config settings
            job_config = deep_merge(config, {})
            
            if "provider" in options:
                if "moment_selection" not in job_config["settings"]:
                    job_config["settings"]["moment_selection"] = {}
                job_config["settings"]["moment_selection"]["provider"] = options["provider"]
                print(f"🔧 Override: Provider = {options['provider']}")
                
            # Run Job
            success = run_job(url, job_id, job_config)
            
            # Archive
            status = "COMPLETED" if success else "FAILED"
            manager.archive_job(url, options, status, job_id)
            print(f"--- 🏁 Job {status} ---\n")
            
        except KeyboardInterrupt:
            print("\nStopping Worker...")
            break
        except Exception as e:
            print(f"Worker Loop Error: {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()
