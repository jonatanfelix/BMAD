import logging
import sys
from pathlib import Path
import time
import random
import os
import yaml

# Fix Bug #105: Unified Version String
__version__ = "3.1.0"

# Force UTF-8 for Emojis on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

print("\n\n" + "="*50)
print("!!! LOADED NEW RUNNER.PY V3.2 (IPC MODE) !!!")
print("="*50 + "\n\n")

# Add project root to path
sys.path.append(str(Path(__file__).parent))

from modules.telegram_bot import TelegramApprovalBot
from modules.downloader_v2 import download_video
from modules.framing_analyzer import FramingAnalyzer # Legacy/Fallback input
from modules.audio_probe import AudioProbe # v1.1
from modules.decision import DecisionEngine # v1.1
from modules.audio_extractor import extract_audio
from modules.transcriber import transcribe_audio
from modules.subtitle_generator import SubtitleGenerator
from modules.renderer import render
from modules.moment_selector import LocalPreFilter
from modules.llm_provider import GroqProvider, GeminiProvider, LocalProvider, get_provider, ViralClipDetector, ClipCandidate
from modules.utils import setup_logger, StateManager, safe_delete
from modules.queue_manager import QueueManager
from modules.config import ConfigValidator, ConfigMerger
import argparse
import shutil
import json
import os
from dotenv import load_dotenv, find_dotenv

# Load env explicitly from BMAD directory
env_path = Path(__file__).parent / ".env"
load_success = load_dotenv(env_path, override=True)


class ProcessResult:
    """Container for subprocess execution results"""
    def __init__(self, returncode: int, stdout: str, stderr: str):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
    
    def __repr__(self):
        return f"ProcessResult(rc={self.returncode})"

def substitute_env_vars(config):
    """Recursively replace ${VAR} with environment variables."""
    if isinstance(config, dict):
        return {k: substitute_env_vars(v) for k, v in config.items()}
    elif isinstance(config, list):
        return [substitute_env_vars(v) for v in config]
    elif isinstance(config, str):
        # Handle simple ${VAR} case
        if config.startswith("${") and config.endswith("}"):
            env_var = config[2:-1]
            return os.environ.get(env_var, config) # Return original (literal) if not found, or maybe empty string? 
            # Better: if not found, keep it as is, or raise warning? 
            # Let's keep it as is to avoid breaking literal strings that look like vars.
        return config
    else:
        return config

def load_config():
    config_path = Path("config/app_config.yaml")
    if not config_path.exists():
        raise FileNotFoundError("Config file missing: config/app_config.yaml")
    
    raw_config = yaml.safe_load(config_path.read_text())
    config = substitute_env_vars(raw_config)

    # ROBUSTNESS FIX: Check Telegram Token
    tg = config.get("telegram", {})
    token = str(tg.get("bot_token", ""))
    if tg.get("enabled") and (not token or token.startswith("${") or ":" not in token):
        print(f"⚠️ WARNING: Telegram Token Invalid ('{token}'). Disabling Telegram Approval to prevent crash.")
        config["telegram"]["enabled"] = False

    return config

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
    for key, value in override_dict.items():
        if isinstance(value, dict) and key in result:
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result

def upload_approved_clips(job_id, config):
    """
    Upload approved clips to YouTube.
    Called after user approves job.
    """
    logger = logging.getLogger(__name__)
    job_dir = Path(config['paths']['output_dir']) / job_id
    state_mgr = StateManager(job_dir)
    state = state_mgr.load()
    
    # Check if job is approved
    approval_stage = state.get('stages', {}).get('APPROVAL', {})
    if approval_stage.get('status') != 'APPROVED':
        raise ValueError(f"Job {job_id} not approved for upload")
    
    # Get clips to upload
    all_clips = approval_stage.get('result', {}).get('clips', [])
    if not all_clips:
        raise ValueError(f"No clips found for job {job_id}")
    
    # Filter by user selection if present
    approved_list = approval_stage.get('result', {}).get('approved_list')
    if approved_list:
        logger.info(f"🎯 Filtering upload to user-selected clips: {approved_list}")
        clips = [c for c in all_clips if c['clip_idx'] in approved_list]
        if not clips:
             logger.warning("⚠️ User selection resulted in 0 clips to upload!")
    else:
        clips = all_clips

    logger.info(f"🚀 Uploading {len(clips)} approved clips to YouTube...")
    
    # Import uploader
    from modules.youtube_uploader import YouTubeUploader, generate_seo_metadata
    from modules.telegram_bot import TelegramApprovalBot # Ensure this is available

    # Initialize Telegram Bot for Status Updates
    tg_config = config.get("telegram", {})
    tg_bot = None
    if tg_config.get("enabled") and tg_config.get("bot_token") and tg_config.get("chat_id"):
        try:
             tg_bot = TelegramApprovalBot(tg_config["bot_token"], tg_config["chat_id"])
             tg_bot.send_message(f"🚀 **Starting Upload to YouTube**\nJob: `{job_id}`\nUploading {len(clips)} clips...")
        except Exception as e:
             logger.warning(f"Failed to init Telegram for upload status: {e}")

    active_profile = config.get('youtube', {}).get('active_profile', 'default')
    uploader = YouTubeUploader(config, profile=active_profile)
    
    # Check authentication
    if not uploader.is_authenticated():
        raise ValueError("YouTube uploader not authenticated. Please configure OAuth credentials.")
    
    # Get provider for SEO generation
    provider_name = config.get('settings', {}).get('moment_selection', {}).get('provider', 'groq')
    from modules.llm_provider import get_provider
    provider = get_provider({'moment_selection': {'provider': provider_name}})
    
    uploaded_videos = []
    for clip in clips:
        clip_idx = clip['clip_idx']
        clip_path = Path(clip['path'])
        moment_data = clip.get('moment', {})
        
        if not clip_path.exists():
            logger.warning(f"Clip {clip_idx} not found: {clip_path}")
            continue
        
        # Generate SEO metadata
        transcript_text = moment_data.get('transcript', '')
        seo = generate_seo_metadata(
            provider,
            f"Clip {clip_idx} from {job_id}",
            transcript_text,
            config.get('settings', {}).get('moment_selection', {}).get('content_type', 'general')
        )
        
        # Upload
        logger.info(f"📤 Uploading clip {clip_idx}...")
        result = uploader.upload_video(
            video_path=str(clip_path),
            title=seo['title'],
            description=seo['description'],
            tags=seo['tags'],
            privacy_status=config.get('youtube', {}).get('privacy_status', 'private')
        )
        
        if result['success']:
            uploaded_videos.append({
                'clip_idx': clip_idx,
                'video_id': result['video_id'],
                'url': result['url'],
                'title': seo['title']
            })
            logger.info(f"✅ Clip {clip_idx} uploaded: {result['url']}")
            if tg_bot:
                tg_bot.send_message(f"✅ **Clip {clip_idx} Uploaded**\nTitle: `{seo['title']}`\n🔗 [Watch Video]({result['url']})")
        else:
            logger.error(f"❌ Clip {clip_idx} upload failed: {result.get('error')}")
    
    # Save upload results
    state_mgr.update_stage("UPLOAD", "DONE", {
        'uploaded_count': len(uploaded_videos),
        'videos': uploaded_videos,
        'timestamp': time.time()
    })
    
    logger.info(f"✨ Upload complete: {len(uploaded_videos)}/{len(clips)} clips uploaded")
    if tg_bot:
         tg_bot.send_message(f"🏁 **All Uploads Finished!**\nSuccessful: {len(uploaded_videos)}/{len(clips)}")
    return uploaded_videos


def resume_job_upload(job_id, config):
    """
    Resume a job from WAITING_APPROVAL state and proceed to upload.
    """
    job_dir = Path(config["paths"]["output_dir"]) / job_id
    if not job_dir.exists():
        return False, "Job directory not found"
        
    logger = setup_logger(job_id, job_dir / "job.log")
    logger.info(f"⏯️ Resuming Job {job_id} for Upload...")
    
    state_mgr = StateManager(job_dir)
    state = state_mgr.load()
    
    # Verify State
    if state["stages"].get("APPROVAL", {}).get("status") != "WAITING":
        return False, "Job is not waiting for approval"

    try:
        # Load clips info
        moment_result = state["stages"].get("MOMENT_SELECTION", {}).get("result", {})
        extracted_clips = moment_result.get("clips", [])
        
        # If single clip legacy mode (shouldn't happen with new pipeline but safe to have)
        if not extracted_clips:
            # Single clip logic... (omitted for brevity as we use multi-clip)
            pass

        # Process uploads for all clips
        from modules.youtube_uploader import YouTubeUploader, generate_seo_metadata
        # Need provider for SEO? 
        # Provider is not stored in state... fallback to Local or re-instantiate based on config
        provider = LocalProvider() 
        
        for clip_data in extracted_clips:
            clip_idx = clip_data['clip_idx']
            upload_key = f"UPLOAD_{clip_idx}"
            
            # Skip if already done
            if state["stages"].get(upload_key, {}).get("status") == "DONE":
                continue
                
            logger.info(f"🚀 Uploading (clip {clip_idx})...")
            
            active_profile = config.get("youtube", {}).get("active_profile", "default")
            uploader = YouTubeUploader(config, profile=active_profile)
            
            if not uploader.is_authenticated():
                 return False, "YouTube Uploader not authenticated"
            
            # Re-generate SEO or load from somewhere? 
            # We can re-generate using the transcript in clip_data
            moment_data = clip_data.get('moment', {})
            transcript_text = moment_data.get('transcript', '')
            
            seo = generate_seo_metadata(
                provider, 
                f"Clip {clip_idx} from Job {job_id}",
                transcript_text,
                config["settings"]["moment_selection"].get("content_type", "general")
            )
            
            output_clip = job_dir / f"output_vertical_{clip_idx}.mp4"
            
            result = uploader.upload_video(
                video_path=str(output_clip),
                title=seo['title'],
                description=seo['description'],
                tags=seo['tags'],
                privacy_status=config["youtube"].get("privacy_status", "private")
            )
            
            if result['success']:
                state_mgr.update_stage(upload_key, "DONE", result)
                logger.info(f"✅ Upload Success: {result['url']}")
            else:
                logger.error(f"Upload Failed: {result.get('error')}")
                state_mgr.update_stage(upload_key, "FAILED", result.get('error'))
                return False, result.get('error')

        state_mgr.update_stage("APPROVAL", "APPROVED")
        return True, "Uploads completed"

    except Exception as e:
        logger.error(f"Resume failed: {e}")
        return False, str(e)


def run_job(url, job_id, config, status_callback=None, log_callback=None, log_file_override=None, niche="auto"):
    """
    Execute complete video processing pipeline with production-grade error handling.
    """
    # Security: Validate Job ID
    import re
    if not job_id or not re.match(r'^[a-zA-Z0-9_-]+$', job_id):
        logger = logging.getLogger("secure_runner")
        logger.error(f"Invalid job_id: {job_id}")
        return False

    # job_id is passed as argument
    job_dir = Path(config["paths"]["output_dir"]) / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    
    # Setup Job Logger
    from modules.utils import setup_logger, CallbackHandler
    log_path = Path(log_file_override) if log_file_override else job_dir / "job.log"
    logger = setup_logger(job_id, log_path)
    
    # Attach log callback if provided
    if log_callback:
        handler = CallbackHandler(log_callback)
        handler.setLevel(logging.INFO) # or DEBUG
        logger.addHandler(handler)
        # Also attach to 'modules' logger to capture subprocess logs
        logging.getLogger("modules").addHandler(handler)

    # Fix Bug #82: Insufficient URL Validation (Strict)
    if url:
        if not re.match(r'^https?://(www\.|m\.)?(youtube\.com|youtu\.be)/', url):
             logger.error(f"❌ Invalid URL format: {url}")
             raise ValueError("Invalid URL: Must be a valid YouTube URL")
        
    # Sanitize URL by removing control characters (Fix Bug #63 & #82 Re-check)
    safe_url = re.sub(r'[\x00-\x1F\x7F]', '', url) if url else "Unknown URL"
    logger.info(f"🚀 Starting Job {job_id}: {safe_url}")
    
    state_mgr = StateManager(job_dir)
    state = state_mgr.load()
    
    # Import Cancellation Utils
    from modules.utils import JobCancelledException, check_cancel, cleanup_interim_files
    
    try:
        check_cancel(job_dir)
        
        if status_callback: status_callback("Initializing...", 5)
        # --- 1. Downloader ---
        if state_mgr.load()["stages"].get("DOWNLOAD", {}).get("status") != "DONE":
            check_cancel(job_dir)
            if status_callback: status_callback("Downloading Video...", 10)
            try:
                info = download_video(url, job_dir, max_retries=config["settings"]["max_retries"], job_logger=logger)
                
                # Fix Bug #88: Log Injection in Titles
                safe_title = re.sub(r'[\x00-\x1F\x7F]', '', info.get("title", "Unknown"))
                info["title"] = safe_title
                
                # Save complete metadata for UI history
                state_mgr.update_stage("DOWNLOAD", "DONE", {
                    "title": safe_title,
                    "uploader": info.get("uploader", info.get("channel", "Unknown")),
                    "channel": info.get("channel", info.get("uploader", "Unknown"))
                })
            except Exception as e:
                logger.error(f"Download failed: {e}")
                state_mgr.update_stage("DOWNLOAD", "FAILED", str(e))
                return False
        else:
            logger.info("⏭️ Download skipped (Done)")

        video_path = job_dir / "input.mp4"
        check_cancel(job_dir)
        
        # --- 1.5 MOMENT SELECTION (v2.5) ---
        moment_cfg = config.get("settings", {}).get("moment_selection", {})
        # Backwards compatibility: check ai_clipping if moment_selection not present
        ai_clip_cfg = config.get("settings", {}).get("ai_clipping", {})
        
        use_moment_selection = moment_cfg.get("enabled", False)
        
        # --- Stage 4: Moment Selection ---
        if status_callback: status_callback("Analyzing Content (AI)...", 45)
        if state_mgr.load()["stages"].get("MOMENT_SELECTION", {}).get("status") != "DONE":
                 check_cancel(job_dir)
                 logger.info("🧠 Moment Selection Enabled: Running 2-Stage Pipeline...")
                 
                 # A. Extract Audio (Full)
                 full_audio = job_dir / "audio_full.wav"
                 if not full_audio.exists():
                     check_cancel(job_dir)
                     extract_audio(video_path, full_audio)
                 
                 # === CHECK SMART MODE ===
                 smart_config = config.get("settings", {}).get("smart_mode", {})
                 use_smart_mode = smart_config.get("enabled", False)
                 default_mode = smart_config.get("default_mode", "legacy")
                 
                 if use_smart_mode and default_mode == "smart":
                     logger.info("=" * 80)
                     logger.info("🚀 SMART MODE ENABLED - Using 6-Stage Pipeline")
                     logger.info("=" * 80)
                     
                     try:
                         from modules.smart_pipeline import SmartPipeline
                         
                         # Progress callback
                         def smart_progress(stage, total_stages, message):
                             logger.info(f"[Stage {stage}/{total_stages}] {message}")
                             if status_callback:
                                 progress = 45 + (stage / total_stages) * 40  # 45-85%
                                 status_callback(message, int(progress))
                         
                         # Run smart pipeline
                         pipeline = SmartPipeline(config, full_audio, niche=niche, job_id=job_id)
                         result = pipeline.run(progress_callback=smart_progress)
                         
                         if result['success']:
                             logger.info(f"✅ Smart pipeline complete in {result['stats']['total_time']/60:.1f} min")
                             
                             # Convert smart pipeline clips to standard format
                             ranked_moments = []
                             for idx, clip in enumerate(result['clips'][:5]):  # Top 5
                                 ranked_moments.append({
                                     'start': clip.get('start', 0),
                                     'end': clip.get('end', 0),
                                     'score': clip.get('metrics', {}).get('combined_score', 0.5) * 100,
                                     'reason': f"Smart Pipeline - Score: {clip.get('metrics', {}).get('combined_score', 0.5):.2f}",
                                     'transcript': clip.get('transcript', ''),
                                     'clip_id': idx + 1
                                 })
                             
                             method_used = "smart_pipeline_v1"
                             
                             # Skip full transcription below - already done in smart pipeline
                             transcript_data = {"segments": [], "skip_transcription": True}
                             
                         else:
                             logger.warning("Smart pipeline failed, falling back to legacy mode")
                             use_smart_mode = False  # Trigger fallback
                             
                     except Exception as e:
                         logger.error(f"Smart pipeline error: {e}", exc_info=True)
                         logger.warning("Falling back to legacy transcription mode")
                         use_smart_mode = False
                 
                 # === LEGACY MODE (if smart disabled or failed) ===
                 if not use_smart_mode or default_mode == "legacy":
                     logger.info("📝 LEGACY MODE - Full Transcription")
                     
                     # B. Transcribe (Full) - Ensure we get words
                     full_trans = job_dir / "transcript_full.json"
                     transcript_data = {}
                     if not full_trans.exists():
                         check_cancel(job_dir)
                         # === SUBPROCESS ISOLATION (Windows Fix) ===
                         # We use subprocess to isolate the faster-whisper 0xC0000409 crash on exit.
                         # Even if it crashes at the end, as long as the JSON is written, we are good.
                         import sys
                         import subprocess
                         
                         logger.info(f"🎙️ Starting transcription (subprocess isolation)...")
                         
                         # Fix Bug #99: Granular Progress Updates
                         state_mgr.update_stage("MOMENT_SELECTION", "RUNNING", {"step": "Transcribing Audio"})
                         
                         transcriber_script = Path(__file__).parent / "modules" / "transcriber.py"

                         cmd = [
                             sys.executable, 
                             str(transcriber_script),
                             str(full_audio),
                             "--model", config["settings"]["whisper_model"],
                             "--output", str(full_trans)
                         ]
                         
                         # Check cancel before subprocess
                         check_cancel(job_dir)
                         
                         # Run with check=False so we can handle exit codes manually
                         # On Windows, faster-whisper often exits with 0xC0000409 even on success
                         # CRITICAL: Force UTF-8 to prevent 'charmap' error on emojis
                         # Fix Bug #64: Undefined env variable
                         env = os.environ.copy()
                         env["PYTHONIOENCODING"] = "utf-8"
                         env["PYTHONUTF8"] = "1"

                         # === STAGE 2: TRANSCRIBE ===
                         # This block is for the full transcript, not individual clips.
                         # The original code had a single subprocess call.
                         # The new code introduces a YouTube transcript check first.

                         # Check YT
                         yt_found = False
                         try:
                              from modules.youtube_transcript import get_youtube_transcript, extract_video_id
                              vid = extract_video_id(url)
                              if vid:
                                  td = get_youtube_transcript(vid)
                                  if td:
                                      full_trans.write_text(json.dumps(td), encoding='utf-8')
                                      logger.info("⏭️ Used YouTube Transcript for full video.")
                                      yt_found = True
                                      # state_mgr.update_stage("TRANSCRIBE", "DONE") # This is for the main TRANSCRIBE stage, not MOMENT_SELECTION
                         except Exception as e:
                              logger.warning(f"YT Transcript check failed for full video: {e}")
                         
                         # Default result (Success if skipped)
                         result = ProcessResult(0, "Skipped", "")

                         if not yt_found:
                             logger.info("🎙️ Running Local Whisper (Chunked Mode) for full video...")
                             source_python = sys.executable
                             # Assuming BMAD_DIR is defined somewhere or can be derived.
                             # For now, let's assume the script is run from the project root or transcriber.py is in modules.
                             # The original code used `Path(__file__).parent / "modules" / "transcriber.py"` for the script path.
                             # Let's stick to that.
                             
                             cmd = [
                                 source_python, 
                                 str(transcriber_script),
                                 str(full_audio),
                                 "--model", config["settings"]["whisper_model"],
                                 "--output", str(full_trans),
                                 "--chunked" # Added --chunked for robustness
                             ]
                             
                             # Check cancel before subprocess
                             check_cancel(job_dir)

                             process = subprocess.Popen(
                                 cmd,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, # Merge for simple reading
                                 text=True,
                                 encoding='utf-8', 
                                 errors='replace',
                                 env=env, # Pass the environment variables
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
                             )
                             
                             # Store PID for cancellation kill
                             # This part needs to be adapted for the current context (job_dir, not BMAD_DIR)
                             job_pids = job_dir / "pids.json"
                             current_pids = []
                             if job_pids.exists(): current_pids = json.loads(job_pids.read_text())
                             current_pids.append(process.pid)
                             job_pids.write_text(json.dumps(current_pids))

                             while process.poll() is None:
                                 check_cancel(job_dir)
                                 time.sleep(0.5)
                             
                             stdout_txt, stderr_txt = process.communicate()
                             result = ProcessResult(process.returncode, stdout_txt, stderr_txt)
                         
                         if result.returncode != 0:
                             # Check if file exists anyway (Crash on Exit scenario)
                             if full_trans.exists() and full_trans.stat().st_size > 100:
                                 logger.warning(f"⚠️ Transcriber process crashed (Code {result.returncode}) but output file exists. Treating as SUCCESS.")
                             else:
                                 logger.error(f"❌ Transcription failed (Code {result.returncode}):\nSTDOUT: {result.stdout}\nSTDERR: {result.stderr}")
                                 raise Exception(f"Transcription failed with code {result.returncode}")
                         else:
                             logger.info("✅ Transcription subprocess completed successfully")

                         # Reload from file
                         if full_trans.exists():
                             transcript_data = json.loads(full_trans.read_text(encoding='utf-8'))
                         else:
                             raise Exception("Transcription failed: Output JSON not found")
                     else:
                         logger.info("📄 Loading existing transcript...")
                         transcript_data = json.loads(full_trans.read_text(encoding='utf-8'))
                 
                 check_cancel(job_dir)

                 # Skip moment selection if smart mode already handled it
                 if transcript_data.get("skip_transcription", False):
                     logger.info("⏭️ Skipping legacy moment selection (Smart pipeline completed)")
                     # ranked_moments already set by smart pipeline above
                 else:
                     # get flat words list
                     # get flat words list
                     logger.info("📊 Extracting word timestamps...")
                     all_words = []
                     if "segments" in transcript_data:
                         for seg in transcript_data["segments"]:
                              all_words.extend(seg.get("words", []))
                     logger.info(f"   Found {len(all_words)} words")
                     
                     # C. Local Pre-Filter
                     logger.info("  1️⃣ Running Local Pre-Filter (Loudness + Density)...")
                     state_mgr.update_stage("MOMENT_SELECTION", "RUNNING", {"step": "Analyzing Audio Features"})
                     
                     prefilter = LocalPreFilter(moment_cfg.get("prefilter", {}))
                     logger.info("     Analyzing audio patterns (this may take 1-2 min)...")
                     candidates = prefilter.prefilter(full_audio, all_words)
                     logger.info(f"     Generated {len(candidates)} candidates.")
                 
                 # D. AI Ranking (Provider Factory) or Semantic Analysis
                 if not transcript_data.get("skip_transcription", False):
                     logger.info("  2️⃣ Running AI Analzyer...")
                     state_mgr.update_stage("MOMENT_SELECTION", "RUNNING", {"step": "AI Content Ranking"})
                     check_cancel(job_dir)

                     try:
                         print(f"DEBUG: Calling get_provider with settings keys: {list(config.get('settings', {}).keys())}", flush=True)
                         # provider = get_provider(config["settings"])
                         # Manually instantiate for now if get_provider is flaky, but get_provider should be fixed.
                         # Using Config to decide provider
                         provider_name = config.get("settings", {}).get("moment_selection", {}).get("provider", "local")
                         if provider_name == "groq": provider = GroqProvider()
                         elif provider_name == "gemini": provider = GeminiProvider()
                         else: provider = LocalProvider()
                         
                         logger.info(f"     Using Provider: {provider.__class__.__name__}")
                         
                         # Check Mode
                         mode = config.get("settings", {}).get("moment_selection", {}).get("mode", "viral_pipeline") 
                         
                         check_cancel(job_dir)
                         
                         if mode == "viral_pipeline":
                             # === PRODUCTION VIRAL PIPELINE ===
                             logger.info("     🚀 Mode: Viral Pipeline (Multi-Stage)")
                             
                             detector = ViralClipDetector(config["settings"], provider)
                             
                             # Get segments from full transcript
                             segments = transcript_data.get("segments", [])
                             
                             # Determine genre (default 'general' or from config)
                             content_type = config.get("settings", {}).get("moment_selection", {}).get("content_type", "general")
                             
                             # Run Pipeline
                             viral_clips = detector.find_viral_clips(segments, genre=content_type)
                             
                             # Convert to standard format
                             ranked_moments = []
                             full_segments = transcript_data.get("segments", [])
                             
                             for c in viral_clips:
                                 # Refine boundaries (Snap to sentence)
                                 # Note: ClipCandidate times are already float, but let's ensure they match segment boundaries exactly if possible
                                 # The detector's stage 1 prompt asks for alignment, but LLMs drift.
                                 # Let's verify against segments.
                                 start_time = c.start_time
                                 end_time = c.end_time
                                 
                                 # Find nearest actual segment boundaries
                                 # (Simple nearest neighbor search)
                                 nearest_start_seg = min(full_segments, key=lambda s: abs(s.get('start', 0) - start_time)) if full_segments else None
                                 nearest_end_seg = min(full_segments, key=lambda s: abs(s.get('end', 0) - end_time)) if full_segments else None
                                 
                                 if nearest_start_seg and nearest_end_seg:
                                     # Snap if within 2 seconds deviation (otherwise trust LLM specific timestamp if intended)
                                     # Actually, stricter: trust nearest segment boundary to avoid audio cutoffs.
                                     start_time = nearest_start_seg.get('start', start_time)
                                     end_time = nearest_end_seg.get('end', end_time)
                                 
                                 ranked_moments.append({
                                     'start': start_time,
                                     'end': end_time,
                                     'score': c.scores.get('final_score', 0),
                                     'reason': f"{c.reasoning.get('why_viral', 'High Viral Potential')} (H:{c.scores.get('duration_zone')})",
                                     'transcript': c.transcript_text,
                                     'clip_id': c.clip_id
                                 })
                             
                             method_used = "viral_pipeline_v1"

                         elif mode == "semantic":
                             # === FREWILL MODE ===
                             logger.info("     🧠 Mode: Semantic Segmentation (True Freewill)")
                             full_text_with_timestamps = ""
                             for seg in transcript_data.get("segments", []):
                                 start = seg.get('start', 0)
                                 end = seg.get('end', 0)
                                 text = seg.get('text', '').strip()
                                 full_text_with_timestamps += f"[{start:.1f}s - {end:.1f}s] {text}\n"
                                 
                             ranked_moments = provider.get_semantic_segments(full_text_with_timestamps, config["settings"])
                             method_used = f"{provider_name}_semantic"
                         else:
                             # === LEGACY RANKING MODE ===
                             logger.info("     📊 Mode: Candidate Ranking (Sliding Window)")
                             print("DEBUG: Calling get_ranked_moments...", flush=True)
                             ranked_moments = provider.get_ranked_moments(candidates, config["settings"])
                             method_used = f"{provider_name}_ranking"
                         
                         top_score = ranked_moments[0]['score'] if ranked_moments else 0
                         logger.info(f"     Top Moment Score: {top_score}")
                         
                     except Exception as e:
                         logger.error(f"AI Analysis failed: {e}")
                         # Fix #1: Fallback to pre-filter results
                         logger.warning("⚠️ AI failed. Using pre-filter results (candidates) as fallback.")
                         ranked_moments = [
                             {**c, 'score': 50, 'reason': f'Fallback (Error: {str(e)})'} for c in candidates
                         ]
                         method_used = "fallback_prefilter"
                 
                 check_cancel(job_dir)

                 # Save Artifact
                 moments_file = job_dir / "moments.json"
                 moments_file.write_text(json.dumps({
                     "method": method_used,
                     "moments": ranked_moments
                 }, indent=2), encoding='utf-8')
                 
                 # === MULTI-CLIP GENERATION ===
                 if ranked_moments:
                     from modules.multi_clip_generator import generate_multi_clips
                     
                     clips_per_video = moment_cfg.get("output", {}).get("clips_per_video", 5) # Default 5
                     
                     # Generate multiple clip files
                     extracted_clips = generate_multi_clips(
                         job_dir=job_dir,
                         ranked_moments=ranked_moments,
                         clips_per_video=min(clips_per_video, len(ranked_moments)),
                         video_path=video_path,
                         logger=logger
                     )
                     
                     if not extracted_clips:
                         logger.warning("⚠️ No clips extracted (Overlap or Error). Using full video.")
                         state_mgr.update_stage("MOMENT_SELECTION", "SKIPPED")
                     else:
                         # Store clips info for downstream processing
                         state_mgr.update_stage("MOMENT_SELECTION", "DONE", {
                             'method': method_used,
                             'clips_count': len(extracted_clips),
                             'clips': extracted_clips
                         })
                         
                         # Mark that we need to process multiple clips
                         # Downstream pipeline will detect this and handle accordingly
                         logger.info(f"✅ {len(extracted_clips)} clips ready for processing")
                         
                         # CRITICAL: Reload state so multi-clip detection works
                         state = state_mgr.load()
                 else:
                     logger.warning("⚠️ No moments found. Using full video.")
                     state_mgr.update_stage("MOMENT_SELECTION", "SKIPPED")
        
         
        # === MULTI-CLIP PROCESSING ===
        check_cancel(job_dir)
        # Check if we have extracted clips to process
        moment_result = state["stages"].get("MOMENT_SELECTION", {}).get("result", {})
        extracted_clips = moment_result.get("clips", [])
        
        if extracted_clips:
            logger.info(f"\n🎥 MULTI-CLIP MODE: Processing {len(extracted_clips)} clips")
            
            # Process each clip through the full pipeline
            for clip_data in extracted_clips:
                check_cancel(job_dir)
                
                clip_idx = clip_data['clip_idx']
                clip_path = Path(clip_data['clipped_path'])
                
                if not clip_path.exists():
                    logger.error(f"❌ Clip {clip_idx} file missing!")
                    continue
                
                logger.info(f"\n{'='*60}")
                logger.info(f"🔧 PROCESSING CLIP {clip_idx}/{len(extracted_clips)}")
                logger.info(f"{'='*60}")
                
                # Define clip-specific paths
                audio_clip = job_dir / f"audio_{clip_idx}.wav"
                transcript_clip = job_dir / f"transcript_{clip_idx}.json"
                subs_clip = job_dir / f"subs_{clip_idx}.ass"
                output_clip = job_dir / f"output_vertical_{clip_idx}.mp4"
                
                # Fix #3: Max Duration Limit (300s / 5 min)
                # We need to check actual clip duration
                # Candidates usually have 'start' and 'end'
                # If nested in 'moment' (from multi_clip_generator), extract it
                c_start = clip_data.get('moment', {}).get('start') if 'moment' in clip_data else clip_data.get('start', 0)
                c_end = clip_data.get('moment', {}).get('end') if 'moment' in clip_data else clip_data.get('end', 0)
                
                clip_duration = c_end - c_start
                if clip_duration > 300:
                    logger.error(f"❌ Clip {clip_idx} duration ({clip_duration:.1f}s) exceeds limit (300s). SKIPPING.")
                    state_mgr.update_stage(f"TRANSCRIBE_{clip_idx}", "SKIPPED_TOO_LONG")
                    continue
                
                # 1. Audio Extract
                if state["stages"].get(f"AUDIO_EXTRACT_{clip_idx}", {}).get("status") != "DONE":
                    try:
                        check_cancel(job_dir)
                        logger.info(f"🎵 Extracting audio (clip {clip_idx})...")
                        extract_audio(clip_path, audio_clip)
                        state_mgr.update_stage(f"AUDIO_EXTRACT_{clip_idx}", "DONE")
                    except JobCancelledException: raise
                    except Exception as e:
                        logger.error(f"Audio extract failed (clip {clip_idx}): {e}")
                        continue
                
                # 2. Transcribe
                # 2. Transcribe (Reusable Logic)
                if state["stages"].get(f"TRANSCRIBE_{clip_idx}", {}).get("status") != "DONE":
                    try:
                        check_cancel(job_dir)
                        logger.info(f"📝 Transcribing (clip {clip_idx})...")
                        
                        # Reuse Full Transcript if available
                        full_trans = job_dir / "transcript_full.json"
                        print(f"DEBUG: Checking full_trans: {full_trans} | Exists: {full_trans.exists()}")
                        if full_trans.exists():
                            logger.info(f"♻️ Reusing full transcript for clip {clip_idx}...")
                            try:
                                # Fix Bug: Define start/end from clip_data
                                clip_start = float(c_start)
                                clip_end = float(c_end)
                                
                                full_data = json.loads(full_trans.read_text(encoding='utf-8'))
                                clip_segments = []
                                
                                # Extract segments within range
                                # full_data is {'segments': [...], ...} or List[Dict] (if legacy)
                                # Our youtube_transcript.py returns {'segments': [...]}
                                segments_source = full_data.get('segments', []) if isinstance(full_data, dict) else full_data
                                
                                for seg in segments_source:
                                    # Check overlap
                                    seg_start = seg.get('start', 0)
                                    seg_end = seg.get('end', seg_start + seg.get('duration', 0))
                                    
                                    # If segment is effectively inside the clip window
                                    # Clip window is relative to full video: clip_start -> clip_end
                                    # Adjust timestamps to be relative to clip (start at 0)
                                    if seg_end > clip_start and seg_start < clip_end:
                                        new_seg = seg.copy()
                                        new_seg['start'] = max(0, seg_start - clip_start)
                                        new_seg['end'] = min(clip_end - clip_start, seg_end - clip_start)
                                        
                                        # Fix: Adjust word timestamps
                                        if 'words' in new_seg:
                                            new_words = []
                                            for w in new_seg['words']:
                                                w_start = float(w.get('start', 0))
                                                w_end = float(w.get('end', 0))
                                                # Check word overlap
                                                if w_end > clip_start and w_start < clip_end:
                                                    new_w = w.copy()
                                                    new_w['start'] = max(0, w_start - clip_start)
                                                    new_w['end'] = min(clip_end - clip_start, w_end - clip_start)
                                                    new_words.append(new_w)
                                            new_seg['words'] = new_words

                                        # Only keep if valid duration
                                        if new_seg['end'] - new_seg['start'] > 0.1:
                                            # Fix Overlap: Ensure new segment starts after previous ends
                                            if clip_segments:
                                                prev_end = clip_segments[-1]['end']
                                                if new_seg['start'] < prev_end:
                                                    new_seg['start'] = prev_end
                                                    # Adjust words if segment start moved
                                                    if 'words' in new_seg:
                                                        new_words_adjusted = []
                                                        for w in new_seg['words']:
                                                            if w['start'] < new_seg['start']:
                                                                w['start'] = new_seg['start']
                                                            if w['end'] <= w['start']:
                                                                w['end'] = w['start'] + 0.01 # Keep minimal duration
                                                            if w['end'] > w['start']:
                                                                new_words_adjusted.append(w)
                                                        new_seg['words'] = new_words_adjusted
                                            
                                            # Re-check duration after overlap fix
                                            if new_seg['end'] - new_seg['start'] > 0.1:
                                                clip_segments.append(new_seg)

                                clip_data_out = {"segments": clip_segments, "language": "id"}
                                transcript_clip.write_text(json.dumps(clip_data_out, indent=2), encoding='utf-8')
                                state_mgr.update_stage(f"TRANSCRIBE_{clip_idx}", "DONE")
                            except Exception as e:
                                logger.warning(f"Failed to slice full transcript: {e}. Falling back to Whisper.")

                        # Fallback to local whisper if slicing failed or transcript missing
                        if not transcript_clip.exists() or transcript_clip.stat().st_size == 0:
                            import subprocess
                            import sys
                            # Use transcriber.py instead of isolate_script (which might be missing)
                            transcriber_script = Path(__file__).parent / "modules" / "transcriber.py"
                            
                            cmd = [
                                sys.executable, str(transcriber_script),
                                str(audio_clip),
                                "--model", config["settings"]["whisper_model"],
                                "--output", str(transcript_clip)
                            ]
                            
                            env = os.environ.copy()
                            env["PYTHONIOENCODING"] = "utf-8"
                            
                            process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, encoding='utf-8')
                            while process.poll() is None:
                                try:
                                    check_cancel(job_dir)
                                except JobCancelledException:
                                    process.kill()
                                    try:
                                        process.wait(timeout=5)
                                    except subprocess.TimeoutExpired:
                                        process.kill()
                                    raise
                                time.sleep(0.5)
                        
                        if transcript_clip.exists() and transcript_clip.stat().st_size > 0:
                            state_mgr.update_stage(f"TRANSCRIBE_{clip_idx}", "DONE")
                        else:
                            logger.error(f"Transcription failed (clip {clip_idx})")
                            continue
                    except JobCancelledException: raise
                    except Exception as e:
                        print(f"DEBUG: Exception hit: {e}")
                        import traceback
                        traceback.print_exc()
                        logger.error(f"Transcription failed (clip {clip_idx}): {e}")
                        continue
                
                # 3. Subtitles
                if state["stages"].get(f"SUBTITLE_{clip_idx}", {}).get("status") != "DONE":
                    try:
                        check_cancel(job_dir)
                        logger.info(f"💬 Generating subtitles (clip {clip_idx})...")
                        sub_gen = SubtitleGenerator(config)
                        if sub_gen.generate(transcript_clip, subs_clip):
                            state_mgr.update_stage(f"SUBTITLE_{clip_idx}", "DONE")
                        else:
                            logger.error(f"Subtitle failed (clip {clip_idx})")
                            continue
                    except JobCancelledException: raise
                    except Exception as e:
                        logger.error(f"Subtitle failed (clip {clip_idx}): {e}")
                        continue
                
                # 4. Audio Probe
                probe_clip = state["stages"].get(f"AUDIO_PROBE_{clip_idx}", {}).get("result")
                if not probe_clip:
                    try:
                        probe = AudioProbe(config["settings"])
                        probe_clip = probe.analyze(clip_path)
                        state_mgr.update_stage(f"AUDIO_PROBE_{clip_idx}", "DONE", probe_clip)
                    except Exception as e:
                        logger.warning(f"Audio probe fallback (clip {clip_idx}): {e}")
                        probe_clip = {'audio_spatial': False, 'dominant_side': 'none', 'confidence': 0.0}
                        state_mgr.update_stage(f"AUDIO_PROBE_{clip_idx}", "DONE", probe_clip)
                
                # 5. Decision
                framing_clip = state["stages"].get(f"DECISION_{clip_idx}", {}).get("result")
                if not framing_clip:
                    override_mode = config.get("output", {}).get("framing_mode", "auto")
                    
                    if override_mode != "auto":
                         framing_clip = override_mode
                         state_mgr.update_stage(f"DECISION_{clip_idx}", "DONE", framing_clip)
                         logger.info(f"🧠 Framing OVERRIDE used: {framing_clip}")
                    else:
                        try:
                            engine = DecisionEngine(config)
                            framing_clip = engine.decide(probe_clip)
                            state_mgr.update_stage(f"DECISION_{clip_idx}", "DONE", framing_clip)
                            logger.info(f"🧠 Decision (clip {clip_idx}): {framing_clip}")
                        except Exception as e:
                            logger.warning(f"Decision fallback (clip {clip_idx}): {e}")
                            framing_clip = config["settings"].get("fallback", {}).get("default_mode", "FIT_BLUR")
                            state_mgr.update_stage(f"DECISION_{clip_idx}", "DONE", framing_clip)
                
                # 6. Render
                if state["stages"].get(f"RENDER_{clip_idx}", {}).get("status") != "DONE":
                    try:
                        logger.info(f"🎬 Rendering (clip {clip_idx})...")
                        
                        # Determine skip_subs logic (User Option overrides Config)
                        config_skip = config.get("settings", {}).get("subtitle_generation", {}).get("manual_override", False)
                        user_skip = state.get("options", {}).get("skip_subs", False)
                        final_skip_subs = user_skip or config_skip
                        
                        if user_skip:
                             logger.info("🚫 User requested to SKIP subtitles for this job.")
                        
                        render(clip_path, output_clip, subs_clip, framing_clip, logger=logger, skip_subs=final_skip_subs)
                        state_mgr.update_stage(f"RENDER_{clip_idx}", "DONE", str(output_clip))
                        logger.info(f"✅ Clip {clip_idx} complete: {output_clip.name}")
                    except Exception as e:
                        logger.error(f"Render failed (clip {clip_idx}): {e}")
                        continue
            
            # All clips processed
            logger.info(f"\n{'='*60}")
            logger.info(f"✨ All {len(extracted_clips)} clips processed!")
            logger.info(f"{'='*60}")
            
            # === APPROVAL CHECK ===
            # REFRESH STATE to ensure we see the RENDER results
            state = state_mgr.load()

            # === COLLECT RENDERED CLIPS ===
            rendered_clips = []
            for clip_data in extracted_clips:
                clip_idx = clip_data['clip_idx']
                render_result = state["stages"].get(f"RENDER_{clip_idx}", {}).get("result")
                if render_result:
                    rendered_clips.append({
                        "clip_idx": clip_idx,
                        "path": render_result,
                        "moment": clip_data.get("moment", {})
                    })

            # === TELEGRAM APPROVAL (Multi-Clip) ===
            telegram_config = config.get('telegram', {})
            approval_status = state["stages"].get("APPROVAL", {}).get("status")
            
            logger.info(f"DEBUG TELEGRAM: Enabled={telegram_config.get('enabled')}, Clips={len(rendered_clips)}, Status={approval_status}")
            
            if telegram_config.get('enabled', False) and rendered_clips and approval_status != "APPROVED":
                try:
                    logger.info("📱 Telegram Approval (Distributed Mode) Processing...")
                    
                    # 1. Initialize Local Bot (Sender Only)
                    bot_token = str(telegram_config.get('bot_token', '')).strip()
                    chat_id = str(telegram_config.get('chat_id', '')).strip()
                    
                    if not bot_token or ":" not in bot_token:
                        logger.error("❌ Invalid Telegram Token. Skipping approval.")
                        approved_clips = rendered_clips
                    else:
                        local_bot = TelegramApprovalBot(bot_token, chat_id)
                        
                        # 2. Cleanup Old Decision Files
                        working_dir = Path(job_dir)
                        for f in working_dir.glob("clip_*_decision.json"):
                            try:
                                f.unlink()
                            except: pass

                        # 3. Batch Send
                        pending_clips = [] # List of clip dicts
                        logger.info(f"📤 Sending {len(rendered_clips)} clips via Telegram Worker...")
                        
                        for i, clip in enumerate(rendered_clips):
                            # Include niche in caption if specified
                            niche_info = f" | Niche: {niche}" if niche != "auto" else ""
                            caption = f"Job {job_id} - Clip {clip['clip_idx']} ({i+1}/{len(rendered_clips)}){niche_info}\n{url}"
                            
                            # Use Rich Callback: approve:<job_id>:<clip_idx>
                            msg = local_bot.send_video_for_approval(
                                clip['path'], 
                                caption, 
                                job_id=job_id, 
                                clip_idx=clip['clip_idx']
                            )
                            
                            if msg:
                                pending_clips.append(clip)
                                logger.info(f"   Sent Clip {clip['clip_idx']} (Msg {msg.message_id}). Waiting for worker response...")
                            else:
                                logger.error(f"❌ Failed to send Clip {clip['clip_idx']}. Auto-Keeping.")
                                approved_clips.append(clip) # Fallback
                            
                            time.sleep(2) # Rate limit

                        # 4. Batch Wait (File Polling)
                        logger.info(f"⏳ Polling 'clip_*_decision.json' files for {len(pending_clips)} clips...")
                        
                        approved_clips = []
                        start_wait = time.time()
                        TIMEOUT = 3600 # 1 Hour
                        
                        while pending_clips and (time.time() - start_wait < TIMEOUT):
                            remaining = []
                            for clip in pending_clips:
                                decision_file = job_dir / f"clip_{clip['clip_idx']}_decision.json"
                                
                                if decision_file.exists():
                                    try:
                                        with open(decision_file, 'r') as f:
                                            data = json.load(f)
                                        
                                        action = data.get('action')
                                        user = data.get('user')
                                        
                                        if action == 'approve':
                                            logger.info(f"✅ Clip {clip['clip_idx']} APPROVED by {user}.")
                                            approved_clips.append(clip)
                                        else:
                                            logger.info(f"❌ Clip {clip['clip_idx']} REJECTED by {user}. Deleting.")
                                            safe_delete(Path(clip['path']), job_dir)
                                            
                                        # Cleanup file
                                        try: decision_file.unlink() 
                                        except: pass
                                        
                                    except Exception as e:
                                        logger.error(f"Error reading decision for Clip {clip['clip_idx']}: {e}")
                                        # Keep waiting? Or assume fail? Let's keep waiting.
                                        remaining.append(clip)
                                else:
                                    remaining.append(clip)
                            
                            pending_clips = remaining
                            if pending_clips:
                                time.sleep(2) # Poll interval
                        
                        if pending_clips:
                            logger.warning(f"⚠️ Timeout waiting for: {[c['clip_idx'] for c in pending_clips]}")
                            # Auto-approve or Reject remaining? 
                            # Let's keep them to be safe.
                            approved_clips.extend(pending_clips)

                    # 5. Finalize
                    if not approved_clips:
                         logger.warning("❌ All clips rejected by user.")
                         state_mgr.update_stage("APPROVAL", "REJECTED_ALL")
                         return False

                    logger.info(f"✨ Approval Process Complete. {len(approved_clips)} approved.")
                    rendered_clips = approved_clips 
                    
                    state_mgr.update_stage("APPROVAL", "APPROVED")
                    state_mgr.update_stage("TELEGRAM_APPROVAL", "APPROVED")
                    
                except Exception as e:
                    logger.error(f"Telegram Approval Logic Failed: {e}")
                    import traceback
                    traceback.print_exc()
                    # Fallback: Do not block pipeline on bot error
                    logger.info("⚠️ Proceeding despite Telegram failure (Fallback).")

                    state_mgr.update_stage("APPROVAL", "TELEGRAM_ERROR", {"error": str(e)})
                    return False # Strict Fail

            # === APPROVAL CHECK ===
            # Handle nested config structure (settings.framing.require_approval) or root-level framing
            logger.info(f"🔍 DEBUG CONFIG: Framing={config.get('settings', {}).get('framing', {})}")
            logger.info(f"🔍 DEBUG CONFIG: RootFraming={config.get('framing', {})}")
            
            require_approval = config.get("settings", {}).get("framing", {}).get("require_approval", False)
            if not require_approval:
                 require_approval = config.get("framing", {}).get("require_approval", False)
            
            
            approval_status = state["stages"].get("APPROVAL", {}).get("status")
            
            if require_approval and approval_status != "APPROVED":
                if rendered_clips:
                    logger.info(f"⏸️  Job requires approval before upload ({len(rendered_clips)} clips)")
                    state_mgr.update_stage("APPROVAL", "WAITING", {
                        "clips": rendered_clips,
                        "timestamp": time.time()
                    })
                    return "WAITING_APPROVAL"
            
            # === UPLOAD STAGE (only if not requiring approval) ===
            # === UPLOAD STAGE ===
            if config.get("youtube", {}).get("enabled", False) and rendered_clips:
                
                # Check for existing approval
                current_approval = state["stages"].get("APPROVAL", {}).get("status")
                
                if current_approval == "APPROVED":
                     logger.info("🚀 Starting YouTube upload (MANUAL APPROVED mode)")
                     # Pass just the clips that were approved? Or all rendered? 
                     # Typically rendered_clips matches what was approved.
                     upload_approved_clips(job_id, config)
                
                elif not require_approval:
                    logger.info("🚀 Starting YouTube upload (AUTO mode)")
                    # Auto-approve for the upload function to work
                    state_mgr.update_stage("APPROVAL", "APPROVED", {
                        "auto_approved": True, 
                        "clips": rendered_clips,
                        "approved_at": time.time()
                    })
                    # Call the reusable upload function directly
                    upload_approved_clips(job_id, config)

            # CLEANUP
            # CLEANUP
            if config.get("output", {}).get("cleanup_enabled", False):
                logger.info("🧹 performing cleanup (Safe Mode)...")
                try:
                    # Delete intermediate clip files
                    for item in job_dir.glob("audio_*.wav"): safe_delete(item, job_dir)
                    for item in job_dir.glob("transcript_*.json"): safe_delete(item, job_dir)
                    for item in job_dir.glob("subs_*.ass"): safe_delete(item, job_dir)
                    
                    # Safe delete source video
                    if video_path and video_path.exists():
                        if safe_delete(video_path, job_dir):
                            logger.info(f"   Deleted source video: {video_path.name}")
                        else:
                             logger.warning(f"   Skipped deletion of external source video: {video_path}")
                except Exception as e:
                     logger.warning(f"Cleanup error: {e}")

            
            return True  # Skip single-clip pipeline below
        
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
        
        # Check for config override (Fix for Bug #1: Framing Mode Ignored)
        override_mode = config.get("output", {}).get("framing_mode", "auto")
        
        if not framing_mode or state["stages"].get("DECISION", {}).get("status") != "DONE":
            # If override is active, skip AI decision
            if override_mode != "auto":
                 framing_mode = override_mode
                 state_mgr.update_stage("DECISION", "DONE", framing_mode)
                 logger.info(f"🧠 Framing OVERRIDE used: {framing_mode}")
            else:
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

        if status_callback: status_callback("Extracting Audio...", 20)
        # --- Stage 2: Audio Extraction ---
        if state_mgr.load()["stages"].get("AUDIO_EXTRACT", {}).get("status") != "DONE":
            try:
                audio_path = job_dir / "audio.wav"
                extract_audio(video_path, audio_path)
                state_mgr.update_stage("AUDIO_EXTRACT", "DONE")
            except Exception as e:
                logger.error(f"Audio extract failed: {e}")
                state_mgr.update_stage("AUDIO_EXTRACT", "FAILED", str(e))
                return False
        else:
            logger.info("⏭️ Audio Extract skipped (Done)")

        if status_callback: status_callback("Transcribing Audio...", 30)
        # --- Stage 3: Transcription ---
        transcript_json = job_dir / "transcript.json"
        if state_mgr.load()["stages"].get("TRANSCRIBE", {}).get("status") != "DONE":
            try:
                # Use subprocess to isolate CTranslate2/Whisper crash on Windows
                logger.info(f"🎙️ Transcribing (subprocess): {audio_path.name}")
                
                cmd = [
                    sys.executable, 
                    str(Path(__file__).parent / "modules" / "transcriber.py"),
                    str(audio_path),
                    "--model", config["settings"]["whisper_model"],
                    "--output", str(transcript_json)
                ]
                
                env = os.environ.copy()
                env["PYTHONIOENCODING"] = "utf-8"
                
                # Check for crash but success (the specific Windows bug)
                result = subprocess.run(cmd, capture_output=True, text=True, env=env, encoding='utf-8')
                
                # Log output for debugging
                if result.stdout: logger.info(f"Transcriber Output: {result.stdout[:200]}...")
                if result.stderr: logger.warning(f"Transcriber Stderr: {result.stderr[:200]}...")

                if transcript_json.exists() and transcript_json.stat().st_size > 0:
                     logger.info("✅ Transcription subprocess success (File created)")
                     state_mgr.update_stage("TRANSCRIBE", "DONE")
                else:
                     raise Exception(f"Transcription failed (No output). Exit: {result.returncode}, Err: {result.stderr}")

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

        # --- 9. Telegram Approval (IPC Mode) ---
        telegram_config = config.get('telegram', {})
        if telegram_config.get('enabled', False):
            logger.info("📱 Telegram Approval Enabled (IPC Mode)")
            
            # Check if already approved
            approval_status = state["stages"].get("TELEGRAM_APPROVAL", {}).get("status")
            
            if approval_status != "APPROVED":
                try:
                    bot_token = telegram_config.get('bot_token')
                    chat_id = telegram_config.get('chat_id')
                    
                    if not bot_token or not chat_id:
                        logger.warning("⚠️ Telegram enabled but token/chat_id missing. Skipping.")
                    else:
                        bot_token = str(bot_token).strip()
                        chat_id = str(chat_id).strip()
                        
                        logger.info(f"🔑 Telegram Token (Masked): {bot_token[:5]}...{bot_token[-5:]}")
                        
                        bot = TelegramApprovalBot(bot_token, chat_id)
                        
                        # Use output_video (Defined in Render Block)
                        # Fallback if variable missing in scope (Unlikely)
                        target_video = output_video if 'output_video' in locals() else (job_dir / "output_vertical.mp4")
                        
                        # Determine Index (Default to 1)
                        current_idx = clip_idx if 'clip_idx' in locals() else 1
                        
                        # Send Video
                        logger.info(f"📤 Sending video to Telegram (Clip {current_idx})...")
                        niche_info = f" | Niche: {niche}" if niche != "auto" else ""
                        msg = bot.send_video_for_approval(
                            str(target_video), 
                            caption=f"Job {job_id} [{current_idx}]{niche_info}\n{url}",
                            job_id=job_id,
                            clip_idx=current_idx
                        )
                        
                        if msg:
                            state_mgr.update_stage("TELEGRAM_APPROVAL", "WAITING", {"message_id": msg.message_id})
                            
                            # Wait for IPC Decision
                            logger.info("⏳ Waiting for user approval on Telegram (IPC)...")
                            approved = bot.wait_for_approval(
                                msg.message_id, 
                                job_dir=job_dir,
                                clip_idx=current_idx,
                                timeout_seconds=3600
                            )
                            
                            if approved:
                                logger.info("✅ Jobs APPROVED via Telegram!")
                                state_mgr.update_stage("TELEGRAM_APPROVAL", "APPROVED")
                            elif approved is False:
                                logger.info("❌ Job REJECTED via Telegram.")
                                state_mgr.update_stage("TELEGRAM_APPROVAL", "REJECTED")
                                return False # Stop processing
                            else:
                                logger.error("⚠️ Telegram approval timed out.")
                                state_mgr.update_stage("TELEGRAM_APPROVAL", "TIMEOUT")
                                return False 
                        else:
                             logger.error("❌ Failed to send Telegram video (Message Object Null).")
                except Exception as e:
                     logger.error(f"Telegram Approval CRITICAL ERROR: {e}")
                     # Do not crash the job, just skip approval
            else:
                 logger.info("⏭️ Telegram Approval skipped (Already Approved)")

        logger.info(f"✨ Job {job_id} Completed! Output: {output_video}")
        return True
    
        return True
    
    except JobCancelledException:
        logger.warning(f"🛑 Job {job_id} CANCELLED by user.")
        state_mgr.update_stage("CANCELLED", "CANCELLED")
        
        # Cleanup
        logger.info("Cleaning up interim files...")
        cleanup_interim_files(job_dir)
        
        return False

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
    # 1. Parse Arguments (Hybrid Mode: CLI or Daemon)
    parser = argparse.ArgumentParser(description="BMAD Runner")
    parser.add_argument("--youtube_url", help="YouTube URL to process")
    parser.add_argument("--job_id", help="Explicit Job ID")
    parser.add_argument("--config", help="JSON Config String (Overrides)")
    parser.add_argument("--log_file", help="Custom Log File Path")
    parser.add_argument("--output_dir", help="Custom Output Directory")
    parser.add_argument("--mode", choices=["smart", "legacy"], default=None,
                        help="Processing mode: 'smart' (VAD + sampling) or 'legacy' (full transcription). Default from config.")
    parser.add_argument("--niche", choices=["podcast", "comedy", "educational", "motivational", "storytelling", "tutorial", "default", "auto"], default="auto",
                        help="Content niche for Indonesian-optimized viral detection. 'auto' detects genre automatically.")
    
    args, unknown = parser.parse_known_args()

    # Load Base Config
    # Load Base Config
    try:
        config = load_config()
        print(f"🔍 DEBUG: Loaded Config Telegram: {config.get('telegram')}")
    except Exception as e:
        print(f"Config Error: {e}")
        return

    # === MODE A: SINGLE JOB (CLI) ===
    if args.youtube_url and args.job_id:
        print(f"🚀 Starting Single Job Mode: {args.job_id}")
        
        # Merge Runtime Config
        if args.config:
            try:
                runtime_opts = json.loads(args.config)
                # print(f"DEBUG: Merging Config: {runtime_opts}")
                config = ConfigMerger.merge(config, runtime_opts)
            except Exception as e:
                print(f"❌ Config Merge Failed: {e}")
                return
        
        # Override mode if specified via CLI
        if args.mode:
            if "settings" not in config:
                config["settings"] = {}
            if "smart_mode" not in config["settings"]:
                config["settings"]["smart_mode"] = {}
            config["settings"]["smart_mode"]["default_mode"] = args.mode
            print(f"🔧 Mode Override: {args.mode}")

        # Override Output Dir if provided
        if args.output_dir:
            config["paths"]["output_dir"] = args.output_dir

        success = run_job(
            url=args.youtube_url, 
            job_id=args.job_id, 
            config=config, 
            log_file_override=args.log_file,
            niche=args.niche
        )
        sys.exit(0 if success else 1)

    # === MODE B: DAEMON (Queue Loop) ===
    else:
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
                
                # Generate Job ID
                # Generate Job ID
                # Fix Bug #28: Daemon Job ID Collision
                # Fix Bug #51: Random Import moved to top
                job_id = f"job_{int(time.time())}_{random.randint(1000, 9999)}"
                print(f"\n--- 🚀 Processing {job_id} ---")
                print(f"URL: {url}")
                
                # Merge options into config settings
                # Use the new Merger class here too for consistency!
                # But QueueManager returns raw dict options, so we can use Merger directly.
                job_config = ConfigMerger.merge(config, options)
                # Fix Bug #50: Daemon Mode Config Validation
                ConfigValidator.validate(job_config)
                
                if "provider" in options:
                    print(f"🔧 Override: Provider = {options['provider']}")

                if "youtube_profile" in options:
                    print(f"🔧 Override: YouTube Profile = {options['youtube_profile']}")
                    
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
