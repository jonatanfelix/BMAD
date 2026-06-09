import subprocess
import sys
import json
from pathlib import Path

def test_transcription_isolation():
    print("🧪 Testing Transcription Process Isolation...")
    
    # Mock arguments - we'll just check if the script runs and handles arguments
    # We won't actually run a full model as it takes too long/needs GPU
    # Instead we'll rely on the fact that we can call it.
    
    script_path = "isolate_transcription.py"
    
    if not Path(script_path).exists():
        print(f"❌ Error: {script_path} not found!")
        return
        
    print(f"✅ Found {script_path}")
    
    # Test 1: Run with invalid args (should fail gracefully with non-zero exit)
    print("\n1️⃣  Testing Error Handling (Invalid Args)...")
    cmd = [sys.executable, script_path, "--invalid-arg"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    if result.returncode != 0:
        print("✅ Correctly rejected invalid arguments")
        print(f"   Return code: {result.returncode}")
    else:
        print("❌ Should have failed but returned 0")

    # Test 2: Verify Syntax/Import Stability
    # calling with --help ensures imports works (including modules.transcriber)
    print("\n2️⃣  Testing Import Stability (Dry Run)...")
    cmd = [sys.executable, script_path, "--help"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    if result.returncode == 0:
        print("✅ Script imports and executes successfully")
        if "isolate_transcription.py" in result.stdout or "usage:" in result.stdout:
             print("✅ Help output detected")
    else:
        print("❌ Script failed to start/import modules")
        print(result.stderr)

if __name__ == "__main__":
    test_transcription_isolation()
