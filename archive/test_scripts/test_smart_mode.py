"""
Simple test script for Smart Mode functionality
Tests module loading and basic configuration
"""
import sys
from pathlib import Path
import yaml

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

def test_config_loading():
    """Test that config loads with smart mode settings"""
    print("=" * 60)
    print("TEST 1: Config Loading")
    print("=" * 60)
    
    config_path = Path("config/app_config.yaml")
    if not config_path.exists():
        print("[FAIL] Config file not found!")
        return False
    
    config = yaml.safe_load(config_path.read_text())
    
    # Check smart_mode config
    smart_config = config.get("settings", {}).get("smart_mode", {})
    
    print(f"[PASS] Config loaded successfully")
    print(f"   Smart mode enabled: {smart_config.get('enabled', False)}")
    print(f"   Default mode: {smart_config.get('default_mode', 'N/A')}")
    print(f"   VAD threshold: {smart_config.get('vad', {}).get('threshold', 'N/A')}")
    print(f"   Sample duration: {smart_config.get('sampling', {}).get('sample_duration', 'N/A')}s")
    print(f"   Top N candidates: {smart_config.get('sampling', {}).get('top_n', 'N/A')}")
    
    return True

def test_module_imports():
    """Test that all smart mode modules can be imported"""
    print("\n" + "=" * 60)
    print("TEST 2: Module Imports")
    print("=" * 60)
    
    try:
        from modules.legacy.vad_processor import VADProcessor
        print("[PASS] VADProcessor imported")
        
        from modules.legacy.smart_transcriber import SmartTranscriber
        print("[PASS] SmartTranscriber imported")
        
        from modules.legacy.smart_pipeline import SmartPipeline
        print("[PASS] SmartPipeline imported")
        
        return True
    except Exception as e:
        print(f"[FAIL] Import failed: {e}")
        return False

def test_vad_initialization():
    """Test VAD processor initialization"""
    print("\n" + "=" * 60)
    print("TEST 3: VAD Initialization")
    print("=" * 60)
    
    try:
        from modules.legacy.vad_processor import VADProcessor
        
        vad = VADProcessor(threshold=0.5, min_segment_duration=2.0)
        print("[PASS] VAD processor initialized")
        print(f"   Threshold: {vad.threshold}")
        print(f"   Min segment duration: {vad.min_segment_duration}s")
        print(f"   Merge gap: {vad.merge_gap}s")
        
        return True
    except Exception as e:
        print(f"[FAIL] VAD initialization failed: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_transcriber_initialization():
    """Test smart transcriber initialization"""
    print("\n" + "=" * 60)
    print("TEST 4: Smart Transcriber Initialization")
    print("=" * 60)
    
    try:
        from modules.legacy.smart_transcriber import SmartTranscriber
        
        transcriber = SmartTranscriber(model_size="base", sample_duration=7)
        print("[PASS] Smart transcriber initialized")
        print(f"   Model size: {transcriber.model_size}")
        print(f"   Sample duration: {transcriber.sample_duration}s")
        
        return True
    except Exception as e:
        print(f"[FAIL] Transcriber initialization failed: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_cli_mode_flag():
    """Test that --mode flag is available"""
    print("\n" + "=" * 60)
    print("TEST 5: CLI Mode Flag")
    print("=" * 60)
    
    import subprocess
    result = subprocess.run(
        [sys.executable, "runner.py", "--help"],
        capture_output=True,
        text=True
    )
    
    if "--mode {smart,legacy}" in result.stdout:
        print("[PASS] --mode flag available in CLI")
        print("   Choices: smart, legacy")
        return True
    else:
        print("[FAIL] --mode flag not found in CLI help")
        return False

def main():
    """Run all tests"""
    print("\n" + "=" * 60)
    print("SMART MODE TEST SUITE")
    print("=" * 60)
    
    tests = [
        test_config_loading,
        test_module_imports,
        test_vad_initialization,
        test_transcriber_initialization,
        test_cli_mode_flag
    ]
    
    results = []
    for test in tests:
        try:
            result = test()
            results.append(result)
        except Exception as e:
            print(f"\n[FAIL] Test crashed: {e}")
            import traceback
            traceback.print_exc()
            results.append(False)
    
    print("\n" + "=" * 60)
    print("TEST SUMMARY")
    print("=" * 60)
    passed = sum(results)
    total = len(results)
    print(f"Passed: {passed}/{total}")
    
    if passed == total:
        print("\n[SUCCESS] ALL TESTS PASSED! Smart mode is ready to use.")
        print("\nNext steps:")
        print("  1. Test with short video (5-10 min): python runner.py --youtube_url <url> --job_id test_short --mode smart")
        print("  2. Test with full video (73 min): python runner.py --youtube_url <url> --job_id test_full --mode smart")
        return 0
    else:
        print(f"\n[WARNING] {total - passed} test(s) failed. Please fix before proceeding.")
        return 1

if __name__ == "__main__":
    sys.exit(main())
