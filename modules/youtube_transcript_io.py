import requests
import logging
import json
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)

class YouTubeTranscriptIO:
    """
    Provider for YouTube-Transcript.io API
    """
    
    def __init__(self, api_key: str):
        # Support comma-separated keys or list to allow fallback/rotation
        if isinstance(api_key, list):
            self.api_keys = [k.strip() for k in api_key if isinstance(k, str) and k.strip()]
        elif isinstance(api_key, str):
            self.api_keys = [k.strip() for k in api_key.split(',') if k.strip()]
        else:
            self.api_keys = []
            
        self.base_url = "https://www.youtube-transcript.io/api/transcripts"
        
    def get_transcript(self, video_id: str, languages: List[str] = None) -> Optional[List[Dict]]:
        """
        Fetch transcript using external API.
        Returns list of dicts: {'text': str, 'start': float, 'duration': float}
        """
        if not self.api_keys:
            logger.warning("YouTubeTranscriptIO: No API Keys provided.")
            return None
            
        payload = {
            "ids": [video_id]
        }
        
        for i, key in enumerate(self.api_keys):
            headers = {
                "Authorization": f"Basic {key}",
                "Content-Type": "application/json"
            }
            
            try:
                # Only log key masking for security if needed, or just index
                logger.info(f"Requesting transcript from YouTube-Transcript.io for {video_id} (Key {i+1}/{len(self.api_keys)})...")
                response = requests.post(self.base_url, headers=headers, json=payload, timeout=30)
                
                if response.status_code != 200:
                    logger.warning(f"Key {i+1} failed with status {response.status_code}: {response.text}")
                    # If it's a client error like 400 (Bad Request), retrying might not help unless it's key-specific
                    # But 401 (Unauthorized), 402 (Payment), 403 (Forbidden), 429 (Too Many Requests) are definitely candidates for retry
                    if response.status_code in [401, 402, 403, 429, 500, 502, 503, 504]:
                         logger.info("Switching to next API key...")
                         continue
                    else:
                         # For other errors (e.g. 404 Not Found), likely video issue, don't retry endlessly
                         return None
                    
                data = response.json()
                
                if not isinstance(data, list) or len(data) == 0:
                    logger.error(f"YouTube-Transcript.io returned unexpected format: {type(data)} - {data}")
                    continue # specific key might be weird? unlikely but safe
                    
                item = data[0]
                logger.info(f"DEBUG: API Item Full: {json.dumps(item)}")
                
                if 'error' in item:
                     logger.error(f"API returned error for video: {item['error']}")
                     # Check if error is quota related
                     if "quota" in item['error'].lower() or "limit" in item['error'].lower():
                         continue
                     return None
                
                # Check for 'tracks' (Actual transcript data)
                if 'tracks' not in item:
                    logger.warning("No 'tracks' key in API response.")
                    # If this is a premium feature missing on this key? Unlikely. 
                    # Usually means no transcript exists.
                    return None
                    
                available_tracks = item['tracks']
                available_languages = item.get('languages', [])
                
                # Map codes to labels (e.g. 'en' -> 'English')
                code_to_label = {}
                for l in available_languages:
                    code_to_label[l.get('languageCode')] = l.get('label')
                
                logger.info(f"Found {len(available_tracks)} tracks. Available languages: {list(code_to_label.keys())}")
                
                # Select best language
                selected_track = None
                
                # Default priority if not provided
                if not languages:
                    languages = ['id', 'en']
                    
                # 1. Try Exact Match (Code -> Label -> Track)
                for lang_code in languages:
                    target_label = code_to_label.get(lang_code)
                    if not target_label:
                        continue
                        
                    for t in available_tracks:
                        if t.get('language') == target_label:
                            selected_track = t
                            logger.info(f"Selected transcript language: {lang_code} ({target_label})")
                            break
                    if selected_track:
                        break
                
                # 2. Fallback to first available if none match
                if not selected_track and available_tracks:
                    selected_track = available_tracks[0]
                    logger.warning(f"Preferred language not found. Using: {selected_track.get('language')}")
                    
                if not selected_track:
                    logger.warning("No usable transcript found in API response.")
                    return None
                    
                # Parse segments
                raw_segments = selected_track.get('transcript', [])
                formatted_segments = []
                
                for seg in raw_segments:
                    try:
                        text = seg.get('text', '')
                        start = float(seg.get('start', 0.0))
                        # API uses 'dur', we need 'duration'
                        duration = float(seg.get('dur', 0.0))
                        
                        formatted_segments.append({
                            'text': text,
                            'start': start,
                            'duration': duration
                        })
                    except ValueError:
                        continue
                        
                # Success! Return the data.
                return formatted_segments
                
            except Exception as e:
                logger.error(f"YouTube-Transcript.io Exception with key {i+1}: {e}")
                continue # Try next key
                
        logger.error("All API keys failed or no transcript found.")
        return None
