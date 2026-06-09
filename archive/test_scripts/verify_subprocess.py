import sys
import subprocess
from pathlib import Path

print("🔍 Dry Run Verification for Transcriber Subprocess")
print(f"Working Directory: {Path.cwd()}")
print(f"Python Executable: {sys.executable}")

transcriber_script = "modules/transcriber.py"
if not Path(transcriber_script).exists():
    print(f"❌ Error: {transcriber_script} not found in CWD")
    sys.exit(1)

cmd = [sys.executable, transcriber_script, "--help"]

print(f"🚀 Running command: {' '.join(cmd)}")
try:
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    
    print(f"Return Code: {result.returncode}")
    if result.returncode == 0:
        print("✅ Success! Help output received:")
        print(result.stdout[:200] + "...") # Show first 200 chars
    else:
        print("❌ Failed!")
        print("STDOUT:", result.stdout)
        print("STDERR:", result.stderr)

except Exception as e:
    print(f"❌ Exception during subprocess: {e}")
