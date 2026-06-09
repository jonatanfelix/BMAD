import os
import sys
import logging
import yaml
import json
from modules.gemini_cli_provider import GeminiCliProvider

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def test_transcript_processing():
    transcript_path = r"d:\BMAD\transkrip.txt"
    if not os.path.exists(transcript_path):
        print(f"File not found: {transcript_path}")
        return

    print(f"Reading {transcript_path}...")
    with open(transcript_path, 'r', encoding='utf-8') as f:
        transcript_text = f.read()

    print(f"Transcript length: {len(transcript_text)} characters")

    # Initialize Provider
    # Load config just in case, though default is fine for test
    fake_config = {
        "moment_selection": {
            "content_type": "podcast",
            "gemini_cli": {
                "model": "gemini-2.5-flash"
            }
        },
        "gemini_cli": { # Top level fallback if needed by some logic
            "model": "gemini-2.5-flash"
        }
    }
    provider = GeminiCliProvider(fake_config)

    print("\n--- Testing validation ---")
    if provider.validate_connection():
        print("✅ Connection validated")
    else:
        print("❌ Connection failed")
        return

    print("\n--- Testing Semantic Segmentation (Viral Hooks) ---")
    # We pass the raw text. The provider usually expects text with timestamps, 
    # which this file has ([00:00:00] ...).
    
    try:
        segments = provider.get_semantic_segments(transcript_text, fake_config)
        
        print(f"\n✅ Found {len(segments)} segments:")
        
        # Save to file for user inspection
        output_file = r"d:\BMAD\gemini_test_output.json"
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(segments, f, indent=2, ensure_ascii=False)
            
        print(f"Full results saved to: {output_file}")
        
        # Print summary to console
        for i, seg in enumerate(segments[:5]): 
            print(f"  {i+1}. [{seg.get('start')}-{seg.get('end')}] Score: {seg.get('score')}")
            print(f"     Reason: {seg.get('reason')}")
            
    except Exception as e:
        print(f"❌ Error during processing: {e}")

if __name__ == "__main__":
    test_transcript_processing()
