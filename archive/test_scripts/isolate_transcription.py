import sys
import argparse
from pathlib import Path
import logging

# Add project root to path
sys.path.append(str(Path(__file__).parent))

from modules.legacy.transcriber import transcribe_audio

def setup_simple_logger():
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    return logging.getLogger("transcriber_cli")

def main():
    # Force UTF-8 for Emojis on Windows
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')

    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    
    logger = setup_simple_logger()
    
    print(f"🚀 [ISOLATED] Starting transcription for {args.audio}")
    try:
        # We don't care about the return value, just the file output
        transcribe_audio(Path(args.audio), args.model, Path(args.output), logger=logger)
        print("✅ [ISOLATED] Transcription finished function call")
    except Exception as e:
        print(f"❌ [ISOLATED] Error: {e}")
        # If file was written, we might still be okay, but allow exit code to reflect error
        if not Path(args.output).exists():
             sys.exit(1)
        
    # Explicit exit to ensure cleanup happens in this process
    print("👋 [ISOLATED] Exiting subprocess")
    sys.exit(0)

if __name__ == "__main__":
    main()
