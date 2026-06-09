from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import TranscriptsDisabled, NoTranscriptFound
from pathlib import Path
import json
import logging
import re
import yaml

logger = logging.getLogger(__name__)

def load_config():
    try:
        config_path = Path(__file__).parents[1] / "config" / "app_config.yaml"
        if config_path.exists():
            with open(config_path, 'r', encoding='utf-8') as f:
                return yaml.safe_load(f)
    except Exception as e:
        logger.warning(f"Failed to load config in youtube_transcript: {e}")
    return {}

def get_youtube_transcript(video_id: str, languages=['id', 'en'], external_api_key: str = None):
    """Get transcript from YouTube (External API -> Local Scraping -> None)"""
    config = load_config()

    # --- Phase 8: External API (YouTube-Transcript.io) ---
    if not external_api_key:
        external_api_key = config.get("youtube", {}).get("youtube_transcript_io_key")
    if external_api_key:
        try:
             from modules.youtube_transcript_io import YouTubeTranscriptIO
             io_provider = YouTubeTranscriptIO(external_api_key)
             external_transcript = io_provider.get_transcript(video_id, languages)
             if external_transcript:
                 logger.info("Successfully retrieved transcript via YouTube-Transcript.io")
                 
                 # Prepare return format
                 full_text = " ".join([seg['text'] for seg in external_transcript])
                 return {
                     "segments": external_transcript,
                     "text": full_text,
                     "language": languages[0] if languages else "unknown" # Estimation
                 }
        except Exception as e_ext:
             logger.warning(f"External API failed: {e_ext}. Falling back to local...")

    # --- Local Fallback (youtube-transcript-api) ---
    try:
        logger.info(f"🔍 Fetching YouTube transcript for {video_id} (Languages: {languages})")
        
        # Instantiate API
        ytt_api = YouTubeTranscriptApi()
        
        # Method 2: Robust Fetch using .list()
        try:
            transcript_list_obj = ytt_api.list(video_id)
            
            # Try to find preferred languages
            try:
                # Note: find_transcript might expect list of strings
                transcript = transcript_list_obj.find_transcript(languages)
                logger.info(f"Found preferred transcript: {transcript.language_code} (Generated: {transcript.is_generated})")
            except:
                # Fallback: Get any available transcript
                # transcript_list_obj is iterable
                transcript = next(iter(transcript_list_obj))
                logger.warning(f"⚠️ Preferred languages {languages} not found. Using fallback: {transcript.language_code} (Generated: {transcript.is_generated})")
            
            # Fetch the actual data
            raw_transcript = transcript.fetch()
            
            # Convert to standard list of dicts (Handle object vs dict)
            transcript_list = []
            for snippet in raw_transcript:
                # Check attributes vs keys
                # FetchedTranscriptSnippet objects have attributes .text, .start, .duration
                # Dicts use string keys
                text = snippet['text'] if isinstance(snippet, dict) else snippet.text
                start = snippet['start'] if isinstance(snippet, dict) else snippet.start
                duration = snippet['duration'] if isinstance(snippet, dict) else snippet.duration
                
                transcript_list.append({
                    'text': text,
                    'start': start,
                    'duration': duration
                })
            
        except Exception as e_list:
            logger.warning(f"api.list failed ({e_list}). Trying api.fetch (legacy)...")
            # Legacy Fallback
            try:
                if hasattr(ytt_api, 'get_transcript'):
                    transcript_list = ytt_api.get_transcript(video_id, languages=languages)
                elif hasattr(ytt_api, 'fetch'):
                    transcript_list = ytt_api.fetch(video_id, languages=languages)
                else:
                    raise AttributeError("No fetch method found")
            except Exception as e_legacy:
                logger.warning(f"Legacy fetch failed: {e_legacy}")
                # Try fetch without languages
                try:
                    transcript_list = ytt_api.fetch(video_id)
                except:
                    return None

        # Convert ke Whisper format (sama seperti sebelumnya)
        
        # Convert ke Whisper format (sama seperti sebelumnya)
        transcript_data = {
            "segments": [],
            "language": languages[0] if languages else "id"
        }
        
        # Reconstruct standard format (kode yang sama)
        current_words = []
        current_start = 0.0
        
        if transcript_list:
            current_start = transcript_list[0]['start']
        
        segment_words = []
        segment_text = []
        
        for i, entry in enumerate(transcript_list):
            start = entry['start']
            duration = entry.get('duration', 2.0)
            text = entry['text']
            
            entry_words = text.split()
            word_duration = duration / max(len(entry_words), 1)
            
            for j, w in enumerate(entry_words):
                word_obj = {
                    "word": w,
                    "start": start + (j * word_duration),
                    "end": start + ((j+1) * word_duration)
                }
                segment_words.append(word_obj)
            
            segment_text.append(text)
            
            # Check if segment duration > 30s
            if (start - current_start) >= 30:
                end_time = start + duration
                transcript_data["segments"].append({
                    "start": current_start,
                    "end": end_time,
                    "text": " ".join(segment_text),
                    "words": segment_words
                })
                
                segment_words = []
                segment_text = []
                if i + 1 < len(transcript_list):
                    current_start = transcript_list[i+1]['start']

        # Flush final
        if segment_text:
            last_entry = transcript_list[-1]
            transcript_data["segments"].append({
                "start": current_start,
                "end": last_entry['start'] + last_entry.get('duration', 0),
                "text": " ".join(segment_text),
                "words": segment_words
            })
            
        # Add full text field (REQUIRED)
        transcript_data["text"] = " ".join([s["text"] for s in transcript_data["segments"]])

        logger.info(f"✅ YouTube transcript obtained: {len(transcript_data['segments'])} segments")
        return transcript_data
        
    except Exception as e:
        logger.warning(f"YouTube transcript failed: {e}")
        return None

def extract_video_id(url: str) -> str:
    """Extract video ID from YouTube URL"""
    try:
        if "v=" in url:
            return url.split("v=")[1].split("&")[0]
        elif "youtu.be/" in url:
            return url.split("youtu.be/")[1].split("?")[0]
        return None
    except:
        return None
