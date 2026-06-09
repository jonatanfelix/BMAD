import sys
import os
import logging
import json
import yaml
from pathlib import Path

# Configure logging to see our INFO messages
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("debug_transcript.log"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("TestFullFlow")

# Add project root to path
sys.path.append(os.getcwd())

from modules.youtube_transcript import get_youtube_transcript
from modules.gemini_analyzer import GeminiAnalyzer

# Fix import error for config
# We need to mock or load environment variables for GeminiAnalyzer
from dotenv import load_dotenv
load_dotenv()

def custom_load_config():
    # Simple loader to ensure GeminiAnalyzer gets the model
    # GeminiAnalyzer reads from env or hardcoded usually, but let's check.
    # It uses google.generativeai.configure(api_key) from env.
    # It initiates self.model = genai.GenerativeModel('gemini-flash-latest') 
    # WAIT! GeminiAnalyzer in d:\BMAD\modules\gemini_analyzer.py has hardcoded model 'gemini-flash-latest' on line 33?
    # I need to check that file. If it's hardcoded, my config change won't affect it!
    # I should check d:\BMAD\modules\gemini_analyzer.py content first.
    pass

# User Video: "Dz9NsO9whpg"
vid = "Dz9NsO9whpg" 

print(f"--- 1. Fetching Transcript for {vid} ---")
# Force use of API key if available
api_key = os.getenv("YOUTUBE_TRANSCRIPT_IO_API_KEY") 
# Actually get_youtube_transcript handles it internally if in env?
# Or we pass it? Let's check get_youtube_transcript signature.
# It has external_api_key arg.
# Let's try to load it from config.

config_path = Path("config/app_config.yaml")
if config_path.exists():
    raw = yaml.safe_load(config_path.read_text(encoding='utf-8'))
    # Extract API Key if stored there? Usually in .env?
    # The user provided key 6996f981c9d33c21ca372e46 in previous turn.
    # I should assume it's in the code or I pass it.
    pass

# We'll rely on the existing logic in youtube_transcript.py which SHOULD use the new module
# If I modified youtube_transcript.py to use it.
# Let's pass the key explicitly just in case.
ext_key = "6996f981c9d33c21ca372e46" 

data = get_youtube_transcript(vid, languages=['id', 'en'], external_api_key=ext_key)

if data:
    print(f"✅ Transcript Success!")
    print(f"Language: {data.get('language')}")
    print(f"Segments: {len(data.get('segments', []))}")
    
    # Save to temp file for analyzer
    temp_json = f"temp_transcript_{vid}.json"
    Path(temp_json).write_text(json.dumps(data), encoding='utf-8')
    
    print(f"\n--- 2. Running Gemini Analyzer (Model Check) ---")
    analyzer = GeminiAnalyzer()
    
    # Update model name dynamically if possible to match config
    # I suspect GeminiAnalyzer might check config or have default.
    # I will inject the model name from my recent config change knowledge.
    # Config says: gemini-2.5-flash
    
    import google.generativeai as genai
    # analyzer.model = genai.GenerativeModel('gemini-2.5-flash') 
    # I'll let it use its default first, but wait, I just changed app_config.
    # Does GeminiAnalyzer read app_config?
    # The previous view_file of gemini_analyzer.py showed:
    # self.model = genai.GenerativeModel('gemini-flash-latest')
    # This is HARDCODED! 
    # I NEED TO FIX THIS in the next step. 
    # For now, I will manually set it in this script to prove it works.
    
    try:
        if hasattr(analyzer, 'model'):
             print(f"Original Analyzer Model: {analyzer.model.model_name}")
             # Force update to 2.5
             analyzer.model = genai.GenerativeModel('gemini-2.5-flash')
             print(f"Updated Analyzer Model to: {analyzer.model.model_name}")
        
        clips = analyzer.analyze_transcript(temp_json)
        
        # print(f"\n✅ Analysis Result:")
        # print(json.dumps(clips, indent=2))
        
        result_file = "test_result.json"
        Path(result_file).write_text(json.dumps(clips, indent=2), encoding='utf-8')
        print(f"\n✅ Analysis Complete! Results saved to {result_file}")
        
        # Cleanup
        os.remove(temp_json)
        
    except Exception as e:
        print(f"❌ Analysis Failed: {e}")

else:
    print("❌ Transcript Failed.")
