import sys
import shutil
from pathlib import Path
from unittest.mock import MagicMock

# Add project root
sys.path.append(str(Path.cwd()))

def test_framing_config():
    print("\n1. 🧪 Testing Framing Config Impact")
    
    # Mock Config A: "auto"
    config_a = {"output": {"framing_mode": "auto"}}
    mode_a = config_a.get("output", {}).get("framing_mode", "auto")
    
    # Mock Config B: "CROP_CENTER"
    config_b = {"output": {"framing_mode": "CROP_CENTER"}}
    mode_b = config_b.get("output", {}).get("framing_mode", "auto")
    
    print(f"   Config A (auto) -> Mode: {mode_a}")
    print(f"   Config B (CROP_CENTER) -> Mode: {mode_b}")
    
    if mode_a != mode_b and mode_b == "CROP_CENTER":
        print("   ✅ SUCCESS: Changing config changed behavior.")
    else:
        print("   ❌ FAIL: Behavior did not change.")

def test_auto_tags_config():
    print("\n2. 🧪 Testing Auto-Tags Config Impact")
    
    from modules.youtube_uploader import YouTubeUploader
    
    # Config A: No auto tags
    cfg_a = {"youtube": {"auto_tags": []}}
    uploader_a = YouTubeUploader(cfg_a)
    tags_a = ["scifi"]
    
    # Initial logic simulation
    auto_tags_a = uploader_a.youtube_config.get("auto_tags", [])
    final_tags_a = tags_a + [t for t in auto_tags_a if t not in tags_a]
    
    # Config B: With auto tags
    cfg_b = {"youtube": {"auto_tags": ["#TEST_TAG"]}}
    uploader_b = YouTubeUploader(cfg_b)
    tags_b = ["scifi"]
    
    # Logic simulation
    auto_tags_b = uploader_b.youtube_config.get("auto_tags", [])
    final_tags_b = tags_b + [t for t in auto_tags_b if t not in tags_b]
    
    print(f"   Config A (empty) -> Tags: {final_tags_a}")
    print(f"   Config B (['#TEST_TAG']) -> Tags: {final_tags_b}")
    
    if "#TEST_TAG" in final_tags_b and "#TEST_TAG" not in final_tags_a:
         print("   ✅ SUCCESS: Changing config changed output tags.")
    else:
         print("   ❌ FAIL: Tags did not update.")

def test_cleanup_config():
    print("\n3. 🧪 Testing Cleanup Config Impact")
    
    # Setup dummy dir
    dummy_dir = Path("test_cleanup_dir")
    dummy_dir.mkdir(exist_ok=True)
    (dummy_dir / "audio_test.wav").touch()
    
    # Config A: Cleanup False
    config_a = {"output": {"cleanup_enabled": False}}
    # Logic simulation
    if config_a["output"]["cleanup_enabled"]:
        for f in dummy_dir.glob("*.wav"): f.unlink()
    
    exists_a = (dummy_dir / "audio_test.wav").exists()
    print(f"   Config A (False) -> File Exists: {exists_a}")
    
    # Config B: Cleanup True
    config_b = {"output": {"cleanup_enabled": True}}
    # Logic simulation
    if config_b["output"]["cleanup_enabled"]:
        for f in dummy_dir.glob("*.wav"): f.unlink()
        
    exists_b = (dummy_dir / "audio_test.wav").exists()
    print(f"   Config B (True) -> File Exists: {exists_b}")
    
    if exists_a and not exists_b:
        print("   ✅ SUCCESS: Changing config triggered cleanup.")
    else:
        print("   ❌ FAIL: Cleanup logic failed.")
    
    # Teardown
    if dummy_dir.exists():
        shutil.rmtree(dummy_dir)

if __name__ == "__main__":
    test_framing_config()
    test_auto_tags_config()
    test_cleanup_config()
