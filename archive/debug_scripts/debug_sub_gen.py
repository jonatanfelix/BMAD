import yaml
import json
import logging
from pathlib import Path
from modules.subtitle_generator import SubtitleGenerator

# Mock Config (Matches updated app_config.yaml)
config = {
    "settings": {
        "subtitle_generation": {
            "enabled": True,
            "words_per_phrase": 4,
            "min_phrase_duration": 0.3,
            "rendering": {
                "style": "highlight",
                "font": "Arial",
                "font_size": 60,
                "primary_color": "&H00FFFF",   # Yellow (Active)
                "secondary_color": "&HFFFFFF", # White (Inactive)
                "outline_color": "&H000000",   # Black
                "outline_width": 3.0,
                "colorful": {
                    "palette": "rainbow",
                    "saturation": 0.8
                }
            }
        }
    }
}

# Mock Transcript
transcript = {
    "segments": [
        {
            "words": [
                {"word": "KALAU", "start": 0.0, "end": 0.5},
                {"word": "KATA", "start": 0.5, "end": 1.0},
                {"word": "ORANG", "start": 1.0, "end": 1.5},
                {"word": "JAWA", "start": 1.5, "end": 2.0}
            ]
        }
    ]
}

def main():
    logging.basicConfig(level=logging.INFO)
    
    # Write mock files
    Path("debug_transcript.json").write_text(json.dumps(transcript), encoding='utf-8')
    
    # Run Generator
    print("🎨 Generating Highlight 'Pop' Subtitles...")
    gen = SubtitleGenerator(config)
    gen.generate("debug_transcript.json", "debug_highlight.ass")
    
    # Read Result
    content = Path("debug_highlight.ass").read_text(encoding='utf-8')
    print("\n--- OUTPUT CONTENT ---")
    print(content)
    print("----------------------")

if __name__ == "__main__":
    main()
