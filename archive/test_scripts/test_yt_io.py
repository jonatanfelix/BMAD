import requests
import json
import logging

# Setup Logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

API_KEY = "6996f981c9d33c21ca372e46"
URL = "https://www.youtube-transcript.io/api/transcripts"
VIDEO_ID = "jNQXAC9IVRw" # Me at the zoo (Short, has captions)

def test_api():
    logger.info(f"🚀 Testing YouTube-Transcript.io API for Video: {VIDEO_ID}")
    
    headers = {
        "Authorization": f"Basic {API_KEY}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "ids": [VIDEO_ID]
    }
    
    try:
        logger.info("Sending Request...")
        response = requests.post(URL, headers=headers, json=payload, timeout=30)
        
        logger.info(f"Status Code: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            logger.info("✅ Response Received!")
            print(json.dumps(data, indent=2))
            
            # Check structure
            if isinstance(data, list):
                logger.info("Response is a LIST.")
                if len(data) > 0:
                    item = data[0]
                    logger.info(f"First item keys: {list(item.keys())}")
                    
                    if 'transcripts' in item:
                        transcripts = item['transcripts']
                        logger.info(f"Found {len(transcripts)} separate transcripts/languages.")
                        for t in transcripts:
                            lang = t.get('languageCode', 'unknown')
                            is_generated = t.get('isGenerated', False) # Guessing key
                            logger.info(f"- Language: {lang}")
                            
                            # Inspect content of one
                            if 'transcript' in t:
                                segments = t['transcript']
                                logger.info(f"  Segments: {len(segments)}")
                                if len(segments) > 0:
                                    logger.info(f"  First segment: {segments[0]}")
            elif isinstance(data, dict):
                if VIDEO_ID in data:
                    print("\nContent Preview:")
                    transcript = data[VIDEO_ID]

                
        else:
            logger.error("❌ Request Failed")
            logger.error(f"Response: {response.text}")
            
    except Exception as e:
        logger.error(f"❌ Exception: {e}")

if __name__ == "__main__":
    test_api()
