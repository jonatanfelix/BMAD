import sys
from pathlib import Path
import time
import subprocess
import requests
import json
from unittest.mock import MagicMock
import os

# Add project root
sys.path.append(str(Path.cwd()))

def run_demo():
    print("🚀 STARTING BMAD SYSTEM DEMO")
    print("============================")
    
    # Paths
    runtime_dir = Path("runtime")
    queue_file = runtime_dir / "queue.txt"
    history_file = runtime_dir / "history.txt"
    job_001_dir = runtime_dir / "jobs" / "job_001"
    
    # Cleanup
    if queue_file.exists(): queue_file.write_text("# Queue\n", encoding='utf-8')
    if history_file.exists(): history_file.write_text("# History\n", encoding='utf-8')
    
    # 1. Mock Key Modules (Use Env Vars or modify source? No, mock via script shim?)
    # Since we run `runner.py` as subprocess, we can't easily mock imports unless we create a `runner_mock.py` wrapper.
    # Let's create `runner_mock.py` that mocks modules then imports runner.main
    
    runner_mock_code = """
import sys
from unittest.mock import MagicMock
from pathlib import Path

# Mock Downloader
sys.modules['modules.downloader'] = MagicMock()
sys.modules['modules.downloader'].download_video.return_value = {"title": "Demo Video"}

# Mock Audio/Transcriber
sys.modules['modules.audio_extractor'] = MagicMock()
sys.modules['modules.audio_extractor'].extract_audio.return_value = None

sys.modules['modules.transcriber'] = MagicMock()
sys.modules['modules.transcriber'].transcribe_audio.return_value = {"segments": [{"words": [{"word": "Test", "start": 0, "end": 1}]}]}

# Mock Subtitle Generator
sys.modules['modules.subtitle_generator'] = MagicMock()
mock_sub = MagicMock()
mock_sub.generate.return_value = True
sys.modules['modules.subtitle_generator'].SubtitleGenerator.return_value = mock_sub

# Mock Audio Probe
sys.modules['modules.audio_probe'] = MagicMock()
mock_probe = MagicMock()
mock_probe.analyze.return_value = {'audio_spatial': False, 'confidence': 0.0}
sys.modules['modules.audio_probe'].AudioProbe.return_value = mock_probe

# Mock Framing Analyzer (Legacy)
sys.modules['modules.framing_analyzer'] = MagicMock()
mock_frame = MagicMock()
mock_frame.analyze.return_value = "UNKNOWN"
sys.modules['modules.framing_analyzer'].FramingAnalyzer.return_value = mock_frame

# Mock Decision Engine
sys.modules['modules.decision'] = MagicMock()
mock_dec = MagicMock()
mock_dec.decide.return_value = "FIT_BLUR"
sys.modules['modules.decision'].DecisionEngine.return_value = mock_dec


# Mock PreFilter
sys.modules['modules.moment_selector'] = MagicMock()
mock_pre = MagicMock()
mock_pre.prefilter.return_value = [{"id": 1, "start": 0, "end": 10, "score": 1, "transcript": "Demo"}]
sys.modules['modules.moment_selector'].LocalPreFilter.return_value = mock_pre

# Mock LLM Provider
sys.modules['modules.llm_provider'] = MagicMock()
mock_prov = MagicMock()
mock_prov.get_ranked_moments.return_value = [{"id": 1, "start": 0, "end": 10, "score": 99, "reason": "Demo", "viral_score": 99}]
sys.modules['modules.llm_provider'].GroqProvider.return_value = mock_prov
sys.modules['modules.llm_provider'].LocalProvider.return_value = mock_prov

# Mock Render
sys.modules['modules.renderer'] = MagicMock()
sys.modules['modules.renderer'].render.return_value = True

# Mock Subprocess (to prevent ffmpeg calls)
import subprocess
sys.modules['subprocess'] = MagicMock()
sys.modules['subprocess'].run.return_value = subprocess.CompletedProcess(args=[], returncode=0)

# Import Runner
import runner

# Mock Downloader Side Effect (Create fake input.mp4)
def mock_download(*args, **kwargs):
    job_dir = args[1]
    (job_dir / "input.mp4").write_text("fake video content", encoding='utf-8')
    # Create other expected files to skip logic if needed?
    # runner checks: audio_full.wav, transcript_full.json
    (job_dir / "audio_full.wav").write_text("fake audio")
    (job_dir / "transcript_full.json").write_text('{"segments": []}')
    return {"title": "Demo Title"}

sys.modules['modules.downloader'].download_video.side_effect = mock_download

if __name__ == "__main__":
    runner.main()
"""
    Path("runner_mock.py").write_text(runner_mock_code, encoding='utf-8')
    
    # 2. Start Web Server
    print("🔹 Starting Web Server (ui/app.py) on port 5001...")
    env = os.environ.copy()
    env["FLASK_RUN_PORT"] = "5001" 
    # ui/app.py uses config port, but we can try env var if flask run?
    # ui/app.py line 73: config.get('flask_port', 5000).
    # Since we can't easily change config without editing file, let's just run on 5000 (default)
    # Checks if 5000 is free? Assuming yes.
    web_proc = subprocess.Popen([sys.executable, "ui/app.py"], env=env)
    
    # 3. Start Runner (Worker)
    print("🔹 Starting Worker (runner.py)...")
    worker_proc = subprocess.Popen([sys.executable, "runner_mock.py"])
    
    try:
        time.sleep(3) # Wait for startup
        
        # 4. Submit Job
        print("🔹 Submitting Job via API...")
        url = "http://localhost:5000/submit"
        try:
            resp = requests.post(url, data={"url": "https://demo.com/video", "provider": "groq"})
            if resp.status_code == 200:
                print("✅ Job Submitted Successfully!")
            else:
                print(f"❌ Submit Failed: {resp.status_code} {resp.text}")
                return
        except Exception as e:
            print(f"❌ Connection Failed: {e}")
            return

        # 5. Monitor Status
        print("🔹 Monitoring Status (/api/status)...")
        for i in range(20):
            try:
                stat = requests.get("http://localhost:5000/api/status").json()
                queue_len = stat['queue_count']
                history_len = len(stat['history'])
                
                print(f"   [Headless Browser] T+{i}: Queue={queue_len}, History={history_len}")
                
                if history_len > 0:
                    last_job = stat['history'][0]
                    if last_job['status'] == 'COMPLETED':
                        print("🎉 DEMO SUCCESS: Job Processed & Completed!")
                        print(f"   Details: {last_job}")
                        break
                    elif last_job['status'] == 'FAILED':
                        print("❌ DEMO FAILED: Job failed.")
                        break
            except Exception as e:
                print(f"   Status Check Error: {e}")
                
            time.sleep(2)
            
    finally:
        print("🔹 Shutting Down...")
        web_proc.terminate()
        worker_proc.terminate()
        if Path("runner_mock.py").exists(): Path("runner_mock.py").unlink()

if __name__ == "__main__":
    run_demo()
