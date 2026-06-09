import os
import sys
from pathlib import Path
import ctypes
import site

def check_dll(name):
    print(f"🔎 Checking for {name}...")
    try:
        # Try to find it in PATH
        found = False
        for path in os.environ["PATH"].split(os.pathsep):
            p = Path(path) / name
            if p.exists():
                print(f"   ✅ Found in PATH: {p}")
                found = True
                
                # Try to load it to ensure it's compatible
                try:
                    ctypes.CDLL(str(p))
                    print(f"   ✅ Successfully loaded {name}")
                except Exception as e:
                     print(f"   ❌ Found but failed to load (Architecture mismatch?): {e}")
                break
        
        if not found:
            print(f"   ❌ NOT FOUND in PATH: {name}")
            return False
    except Exception as e:
        print(f"   ⚠️ Error checking {name}: {e}")
        return False
    return True

print("="*60)
print("🔍 BMAD Deep Dependency Analyzer")
print("="*60)

# 1. Simulate the Fix Logic
print("\n[1] Applying PATH Fix Logic...")
if os.name == 'nt':
    # Add venv Scripts
    venv_scripts = Path(sys.prefix) / "Scripts"
    if venv_scripts.exists():
        os.environ["PATH"] += os.pathsep + str(venv_scripts)
        print(f"   + Added: {venv_scripts}")

    # Add torch/lib and NVIDIA
    try:
        site_pkgs = site.getsitepackages()
        for sp in site_pkgs:
            # torch/lib
            torch_lib = Path(sp) / "torch" / "lib"
            if torch_lib.exists():
                os.environ["PATH"] += os.pathsep + str(torch_lib)
                print(f"   + Added: {torch_lib}")
            
            # NVIDIA
            nvidia_path = Path(sp) / "nvidia"
            if nvidia_path.exists():
                for item in nvidia_path.iterdir():
                    bin_path = item / "bin"
                    if bin_path.exists():
                        os.environ["PATH"] += os.pathsep + str(bin_path)
                        print(f"   + Added: {bin_path}")
    except Exception as e:
        print(f"   Error scanning site-packages: {e}")

# 2. Check Critical DLLs for faster-whisper / ctranslate2
print("\n[2] Verifying Critical DLLs...")
required_dlls = [
    "zlibwapi.dll",      # Crucial for cuDNN
    "cublas64_11.dll",   # CUDA BLAS (version may vary)
    "cublas64_12.dll",   # CUDA BLAS (newer)
    "cudnn_ops_infer64_8.dll" # cuDNN
]

results = {dll: check_dll(dll) for dll in required_dlls}

# 3. Test Import
print("\n[3] Testing 'faster_whisper' Import...")
try:
    from faster_whisper import WhisperModel
    print("   ✅ Import successful! DLLs are linking correctly.")
except ImportError as e:
    print(f"   ❌ Import failed: {e}")
except Exception as e:
    print(f"   ❌ Crash during import: {e}")

print("\n" + "="*60)
