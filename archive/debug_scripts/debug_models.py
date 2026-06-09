import google.generativeai as genai
import os
from pathlib import Path
from dotenv import load_dotenv

root_dir = Path(__file__).parent.parent
env_path = root_dir / ".env"
if not env_path.exists():
    env_path = Path(__file__).parent / ".env" # Fallback
    
load_dotenv(env_path)

api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    print("❌ No API Key found")
else:
    genai.configure(api_key=api_key)
    print("Listing Models...")
    try:
        for m in genai.list_models():
            if 'generateContent' in m.supported_generation_methods:
                print(m.name)
    except Exception as e:
        print(f"Error listing models: {e}")
