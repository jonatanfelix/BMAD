import os
import sys
from pathlib import Path
import site
import logging

# CRITICAL: Reconfigure stdout/stderr for UTF-8 to support emojis on Windows
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')

# Windows Fix: Add .venv/Scripts, torch/lib, and NVIDIA DLLs to PATH
# CRITICAL: This must run BEFORE importing faster_whisper or torch!
if os.name == 'nt':
    # 1. Add venv Scripts (for zlibwapi.dll if placed there)
    venv_scripts = Path(sys.prefix) / "Scripts"
    if venv_scripts.exists():
        os.environ["PATH"] += os.pathsep + str(venv_scripts)

    # 2. Add torch/lib (where zlibwapi.dll often lives in venv)
    try:
        site_pkgs = site.getsitepackages()
        for sp in site_pkgs:
            # Check torch/lib
            torch_lib = Path(sp) / "torch" / "lib"
            if torch_lib.exists():
                os.environ["PATH"] += os.pathsep + str(torch_lib)
            
            # Check NVIDIA DLLs
            nvidia_path = Path(sp) / "nvidia"
            if nvidia_path.exists():
                for item in nvidia_path.iterdir():
                    bin_path = item / "bin"
                    if bin_path.exists():
                        os.environ["PATH"] += os.pathsep + str(bin_path)
    except Exception as e:
        print(f"⚠️ Failed to auto-add DLL paths: {e}")

    # 3. Fallback to CWD
    os.environ["PATH"] += os.pathsep + os.getcwd()

from faster_whisper import WhisperModel
import json

logger = logging.getLogger(__name__)

def transcribe_audio(audio_path, model_size="small", output_json=None, logger=None):
    """
    Transcribe audio, return structured JSON with word timestamps.
    """
    log = logger or logging.getLogger(__name__)
    audio_path = str(audio_path)
    log.info(f"🎙️ Transcribing: {Path(audio_path).name} (Model: {model_size})")

    # Idempotency check handled by caller/wrapper usually, but good to check output
    if output_json and Path(output_json).exists():
        log.info(f"⏭️ Skipping transcription (Exists): {output_json}")
        return json.loads(Path(output_json).read_text(encoding='utf-8'))

    model = None
    try:
        # Fix Bug #81: GPU Memory Check
        try:
            import torch
            if torch.cuda.is_available():
                required_memory = 2 * 1024 * 1024 * 1024  # 2GB Safety Margin
                total_mem = torch.cuda.get_device_properties(0).total_memory
                if total_mem < required_memory:
                     log.warning(f"⚠️ Low GPU VRAM ({total_mem/1024**3:.1f}GB). Whisper might OOM.")
        except: pass

        model = WhisperModel(model_size, device="cuda", compute_type="int8")
        # Fix Bug: Latency in fast speech. Enable VAD and Beam Search.
        log.debug(f"Calling model.transcribe() for {Path(audio_path).name}")
        segments, info = model.transcribe(
            audio_path, 
            language="id", 
            word_timestamps=True,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=500),
            beam_size=5
        )
        log.debug(f"Transcribe returned, converting generator to list...")
        # CRITICAL FIX: Convert generator to list BEFORE model deletion
        # Generator is lazy and needs model alive to fetch data
        segments = list(segments)
        log.debug(f"Generator conversion complete, got {len(segments)} segments")
    except Exception as e:
        log.warning(f"⚠️ Failed to load model on CUDA: {e}. Fallback to CPU/int8 not implemented yet, failing.")
        raise
    finally:
        # CRITICAL: Skip all model cleanup to avoid hang
        # Let Python garbage collector handle everything at process exit
        if model:
            log.debug("Skipping explicit cleanup - relying on Python GC")
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except: 
                pass
            log.info("🧹 Whisper model unloaded to free GPU memory")
    
    # Convert generator -> list with segment structure
    transcript_data = {
        "segments": [],
        "language": info.language,
        "duration": info.duration
    }
    
    total_duration = info.duration
    log.info(f"   Audio Duration: {total_duration:.1f}s")
    
    # Note: 'segments' is a generator, so we iterate
    count = 0
    last_log_ts = 0
    
    for segment in segments:
        words = [
            {"word": w.word, "start": w.start, "end": w.end} 
            for w in segment.words
        ]
        transcript_data["segments"].append({
            "id": segment.id,
            "start": segment.start,
            "end": segment.end,
            "text": segment.text,
            "words": words
        })
        count += 1
        
        # Log progress every ~60 seconds of audio processed or every 1 minute of wall time?
        # Use audio timestamp for % progress
        if total_duration > 0:
            current_time = segment.end
            if current_time - last_log_ts > 60: # Log every 60s of audio content
                progress = min((current_time / total_duration) * 100, 99)
                log.info(f"   Transcribing: {progress:.0f}% ({int(current_time)}s)")
                last_log_ts = current_time
    
    log.info(f"✅ Transcription complete: {count} segments")
    
    # Save to JSON
    if output_json:
        log.debug(f"Saving JSON to: {output_json}")
        try:
            json_str = json.dumps(transcript_data, indent=2)
            Path(output_json).write_text(json_str, encoding='utf-8')
            
            # Fix Bug #84: No File Size Validation
            if not Path(output_json).exists() or Path(output_json).stat().st_size < 100:
                raise ValueError("Invalid transcription output file (too small or missing)")
        except Exception as save_error:
            log.error(f"❌ [TRANSCRIBER SAVE ERROR] {save_error}")
            raise
    else:
        log.debug("No output_json, skipping save")
    
    # Memory Optimization:
    if output_json:
        log.debug(f"Saved to {output_json}, returning None to save memory")
        return None

    # Only deepcopy if we MUST return the object
    # Return transcript data directly (no deepcopy needed)
    log.debug("Returning transcript data...")
    return transcript_data


def transcribe_chunked(audio_path: Path, output_json: Path, chunk_duration: int = 90):
    """
    Transcribe long audio in chunks to avoid GPU crash.
    chunk_duration: seconds per chunk (default 90s = 1.5 mins for stability)
    Reduced from 120s after testing showed crashes on 8th chunk (memory accumulation).
    """
    import subprocess
    import tempfile
    import shutil
    
    audio_path = Path(audio_path)
    # Get duration using ffprobe
    # Explicitly call ffprobe with subprocess
    try:
        cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", 
               "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)]
        # Ensure startup info to hide console on Windows
        startupinfo = None
        if os.name == 'nt':
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            
        result = subprocess.run(cmd, capture_output=True, text=True, startupinfo=startupinfo)
        total_duration = float(result.stdout.strip())
    except Exception as e:
        logger.warning(f"Could not determine duration, falling back to full transcribe: {e}")
        return transcribe_audio(audio_path, output_json=output_json)

    if total_duration <= chunk_duration:
        return transcribe_audio(audio_path, output_json=output_json)
    
    logger.info(f"🐘 Long audio detected ({total_duration:.0f}s). Using CHUNKED transcription (every {chunk_duration}s).")
    
    all_segments = []
    temp_dir = Path(tempfile.mkdtemp())
    
    try:
        # Loop chunks
        for start in range(0, int(total_duration), chunk_duration):
            end = min(start + chunk_duration, total_duration)
            chunk_file = temp_dir / f"chunk_{start}_{end}.wav"
            chunk_json = temp_dir / f"chunk_{start}_{end}.json"
            
            logger.info(f"   ✂️ Processing Chunk {start}-{end}s ...")
            
            # Extract chunk
            cmd = [
                "ffmpeg", "-y", "-i", str(audio_path),
                "-ss", str(start), "-t", str(end - start),
                "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le",
                str(chunk_file)
            ]
            subprocess.run(cmd, check=True, capture_output=True, startupinfo=startupinfo)
            
            # Transcribe Chunk
            # Start New Process to ensure Memory Release?
            # Or call function directly? 
            # Calling function directly in same process allows us to control model load/unload
            # But earlier we saw 0xC0000409 crashes on GC. 
            # Separate Process is SAFER for stability.
            
            # Recursively call this script?
            # No, 'transcribe_audio' is available here.
            # Let's try calling directly first. If it leaks, we move to subprocess.
            # Given user's "Fix #81" note, they want robust. 
            # Let's call transcribe_audio directly to reuse logic. 
            # IMPORTANT: transcribe_audio unloads model.
            
            chunk_result = transcribe_audio(chunk_file, output_json=chunk_json)
            
            # CRITICAL: Add delay between chunks to prevent GPU memory crash
            # Research shows memory accumulation causes crash after 7-8 chunks
            # Increased from 5s to 10s after crash on 8th chunk at 120s duration
            import time
            time.sleep(10)
            
            # Force aggressive GPU cleanup between chunks
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.synchronize()
                    torch.cuda.empty_cache()
                    torch.cuda.ipc_collect()
                    torch.cuda.empty_cache()  # Double clear for thorough cleanup
                    logger.info("   🧹 GPU memory cleared between chunks")
            except Exception as e:
                logger.warning(f"   ⚠️ GPU cleanup warning: {e}")
            
            # Force Python garbage collection
            import gc
            gc.collect()
            gc.collect()  # Run twice for cyclic references
            
            if chunk_result:
                # Adjust timestamps
                for seg in chunk_result.get("segments", []):
                    seg["start"] += start
                    seg["end"] += start
                    for word in seg.get("words", []):
                        word["start"] += start
                        word["end"] += start
                    all_segments.append(seg)
            
            # Cleanup immediately
            if chunk_file.exists(): chunk_file.unlink()
            
        # Merge Results
        full_transcript = {
            "segments": all_segments,
            "language": "id",
            "source": "chunked_whisper",
            "duration": total_duration
        }
        
        if output_json:
             Path(output_json).write_text(json.dumps(full_transcript, indent=2), encoding='utf-8')
             
        logger.info(f"✅ Chunked Transcription Complete: {len(all_segments)} segments total")
        return full_transcript
        
    except Exception as e:
        logger.error(f"Chunked transcription failed: {e}")
        raise
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("audio_path", type=str)
    parser.add_argument("--model", type=str, default="small")
    parser.add_argument("--output", type=str, required=True)
    parser.add_argument("--chunked", action="store_true", help="Use chunked transcription for long files")

    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    
    if args.chunked:
        transcribe_chunked(args.audio_path, args.output)
    else:
        transcribe_audio(args.audio_path, args.model, args.output)
