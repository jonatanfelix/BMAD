import sys
from pathlib import Path
from unittest.mock import MagicMock
import logging

# Add project root
sys.path.append(str(Path.cwd()))

# Mock modules BEFORE importing runner
sys.modules['modules.downloader'] = MagicMock()
sys.modules['modules.downloader'].download_video.return_value = {"title": "Mock Video"}

sys.modules['modules.audio_extractor'] = MagicMock()
sys.modules['modules.audio_extractor'].extract_audio.return_value = None

sys.modules['modules.transcriber'] = MagicMock()
sys.modules['modules.transcriber'].transcribe_audio.return_value = {"segments": []}

# Import runner now
import runner
from ui.jobstore import JobStore

def verify_fast_override():
    print("--- Setup Mock Environment ---")
    
    # Setup Queue with Override
    queue_path = Path("runtime/queue.txt")
    if queue_path.exists():
        queue_path.unlink()
        
    store = JobStore(str(queue_path))
    store.create_job("https://mock/video", {"provider": "local"}) # Override
    
    # Setup Config to NOT be local by default
    # We assume app_config.yaml has 'groq' or 'gemini' as default (checked in Step 1.3)
    
    # Run Runner Main
    print("--- Running Runner ---")
    
    # Capture Log Output using Logging Handler
    log_capture_string = io.StringIO()
    ch = logging.StreamHandler(log_capture_string)
    ch.setLevel(logging.INFO)
    logging.getLogger().addHandler(ch)
    
    # We also need to capture print output from main() if it prints
    # But runner.py logs "Using Provider: ..." via logger
    
    try:
        runner.main()
    except Exception as e:
        print(f"Runner crashed: {e}")
    
    log_contents = log_capture_string.getvalue()
    
    print("--- Analyzing Logs ---")
    if "Using Provider: LocalProvider" in log_contents:
        print("✅ SUCCESS: Mock Run used LocalProvider (Override confirmed)")
    else:
        # Check if maybe it printed to file instead?
        # Check job log
        print("Checking file logs...")
        files = list(Path("runtime/jobs").glob("*/job.log"))
        if files:
            last_log = sorted(files)[-1].read_text(encoding='utf-8')
            if "Using Provider: LocalProvider" in last_log:
                 print("✅ SUCCESS: Mock Run used LocalProvider (File Log confirmed)")
            else:
                 print(f"❌ FAIL: Log did not contain LocalProvider. Content:\n{last_log[:500]}...")
                 sys.exit(1)
        else:
             print("❌ FAIL: No log files found.")
             print(f"Captured Stream:\n{log_contents}")
             sys.exit(1)

import io
if __name__ == "__main__":
    verify_fast_override()
