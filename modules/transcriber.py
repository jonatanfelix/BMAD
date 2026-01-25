from faster_whisper import WhisperModel
from pathlib import Path
import json
import logging
import os
import sys
import site

# Windows Fix: Add .venv/Scripts and NVIDIA DLLs to PATH
if os.name == 'nt':
    # 1. Add venv Scripts (for zlibwapi.dll if placed there)
    venv_scripts = Path(sys.prefix) / "Scripts"
    if venv_scripts.exists():
        os.environ["PATH"] += os.pathsep + str(venv_scripts)
    
    # 2. Add NVIDIA DLLs from site-packages (cublas, cudnn, etc)
    try:
        # Get site-packages dirs
        site_pkgs = site.getsitepackages()
        for sp in site_pkgs:
            nvidia_path = Path(sp) / "nvidia"
            if nvidia_path.exists():
                # Scan subdirectories like 'cublas', 'cudnn' for 'bin'
                for item in nvidia_path.iterdir():
                    bin_path = item / "bin"
                    if bin_path.exists():
                        os.environ["PATH"] += os.pathsep + str(bin_path)
    except Exception as e:
        logging.warning(f"⚠️ Failed to auto-add NVIDIA DLL paths: {e}")

    # 3. Fallback to CWD
    os.environ["PATH"] += os.pathsep + os.getcwd()

logger = logging.getLogger(__name__)

def transcribe_audio(audio_path, model_size="small", output_json=None):
    """
    Transcribe audio, return structured JSON with word timestamps.
    """
    audio_path = str(audio_path)
    logger.info(f"🎙️ Transcribing: {Path(audio_path).name} (Model: {model_size})")

    # Idempotency check handled by caller/wrapper usually, but good to check output
    if output_json and Path(output_json).exists():
        logger.info(f"⏭️ Skipping transcription (Exists): {output_json}")
        return json.loads(Path(output_json).read_text(encoding='utf-8'))

    try:
        model = WhisperModel(model_size, device="cuda", compute_type="float16")
    except Exception as e:
        logger.warning(f"⚠️ Failed to load model on CUDA: {e}. Fallback to CPU/int8 not implemented yet, failing.")
        raise
        
    segments, info = model.transcribe(audio_path, language="id", word_timestamps=True)
    
    # Convert generator -> list with segment structure
    transcript_data = {
        "segments": [],
        "language": info.language,
        "duration": info.duration
    }
    
    # Note: 'segments' is a generator, so we iterate
    count = 0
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
    
    logger.info(f"✅ Transcription complete: {count} segments")

    # Save to JSON
    if output_json:
        Path(output_json).write_text(json.dumps(transcript_data, indent=2), encoding='utf-8')
    
    return transcript_data
