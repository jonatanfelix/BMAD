import sys
import os
import json
from pathlib import Path

# Add project root
sys.path.append('d:/BMAD')

from modules.subtitle_generator import SubtitleGenerator

def test_subtitle_margin():
    print("🧪 Testing Subtitle Generation Margin...")
    
    # 1. Create Dummy Transcript
    dummy_transcript = {
        "segments": [
            {"start": 0, "end": 1, "text": "Hello World", "words": [{"start":0, "end":1, "word": "Hello"}]}
        ]
    }
    
    transcript_path = Path("tests/dummy_transcript.json")
    output_ass = Path("tests/dummy_subs.ass")
    
    with open(transcript_path, 'w') as f:
        json.dump(dummy_transcript, f)
        
    # 2. Run Generator
    # Mock config
    config = {
        "subtitle": {
            "font": "Arial",
            "font_size": 48
        }
    }
    
    try:
        gen = SubtitleGenerator(config)
        gen.generate(transcript_path, output_ass)
        
        # 3. Verify Output
        with open(output_ass, 'r', encoding='utf-8') as f:
            content = f.read()
            
        print("\n--- Checking ASS Content ---")
        if "MarginV,450" in content:
            print("✅ SUCCESS: Found 'MarginV,450' in ASS file.")
        else:
            print("❌ FAILURE: 'MarginV,450' NOT found in ASS file.")
            # Print the Style line to debug
            for line in content.splitlines():
                if line.startswith("Style:"):
                    print(f"Found Style: {line}")
                    
    except Exception as e:
        print(f"❌ Test Failed with Exception: {e}")
    finally:
        # Cleanup
        if transcript_path.exists(): transcript_path.unlink()
        if output_ass.exists(): output_ass.unlink()

if __name__ == "__main__":
    test_subtitle_margin()
