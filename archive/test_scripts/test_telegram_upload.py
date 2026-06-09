"""
Test Script for Telegram YouTube Upload Integration
Run this to verify the integration is working correctly.
"""

import sys
from pathlib import Path

# Fix UTF-8 encoding for Windows console
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

# Add project root to path
ROOT_DIR = Path(__file__).parent
sys.path.insert(0, str(ROOT_DIR))

def test_imports():
    """Test that all required modules can be imported"""
    print("Testing imports...")
    
    try:
        from modules.youtube_uploader import YouTubeUploader
        print("  ✅ YouTubeUploader imported")
    except Exception as e:
        print(f"  ❌ YouTubeUploader import failed: {e}")
        return False
    
    try:
        from modules.seo_generator import SEOGenerator
        print("  ✅ SEOGenerator imported")
    except Exception as e:
        print(f"  ❌ SEOGenerator import failed: {e}")
        return False
    
    try:
        from modules.legacy.llm_provider import GroqProvider
        print("  ✅ GroqProvider imported")
    except Exception as e:
        print(f"  ❌ GroqProvider import failed: {e}")
        return False
    
    try:
        import telebot
        print("  ✅ telebot imported")
    except Exception as e:
        print(f"  ❌ telebot import failed: {e}")
        return False
    
    return True

def test_config():
    """Test that config is loadable"""
    print("\nTesting config...")
    
    try:
        import yaml
        config_path = ROOT_DIR / "config" / "app_config.yaml"
        
        if not config_path.exists():
            print(f"  ❌ Config not found at {config_path}")
            return False
        
        with open(config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
        
        print("  ✅ Config loaded successfully")
        
        # Check YouTube config
        youtube_config = config.get('youtube', {})
        if not youtube_config:
            print("  ⚠️  YouTube config missing")
            return False
        
        print(f"  ✅ YouTube enabled: {youtube_config.get('enabled', False)}")
        print(f"  ✅ Privacy status: {youtube_config.get('privacy_status', 'public')}")
        
        # Check credentials
        creds_path = ROOT_DIR / youtube_config.get('credentials_path', 'config/youtube_credentials.json')
        if creds_path.exists():
            print(f"  ✅ Credentials found at {creds_path}")
        else:
            print(f"  ⚠️  Credentials not found at {creds_path}")
            print("     Run: python authenticate_youtube.py")
        
        return True
        
    except Exception as e:
        print(f"  ❌ Config test failed: {e}")
        return False

def test_youtube_auth():
    """Test YouTube authentication status"""
    print("\nTesting YouTube authentication...")
    
    try:
        import yaml
        from modules.youtube_uploader import YouTubeUploader
        
        config_path = ROOT_DIR / "config" / "app_config.yaml"
        with open(config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
        
        active_profile = config.get('youtube', {}).get('active_profile', 'default')
        uploader = YouTubeUploader(config, profile=active_profile)
        
        if uploader.is_authenticated():
            print(f"  ✅ Authenticated for profile: {active_profile}")
            return True
        else:
            print(f"  ⚠️  Not authenticated for profile: {active_profile}")
            print("     Run: python authenticate_youtube.py")
            return False
            
    except Exception as e:
        print(f"  ❌ Authentication test failed: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_seo_generator():
    """Test SEO generator"""
    print("\nTesting SEO generator...")
    
    try:
        import os
        from modules.seo_generator import SEOGenerator
        from modules.legacy.llm_provider import GroqProvider
        
        # Check if Groq API key is set
        if not os.getenv('GROQ_API_KEY'):
            print("  ⚠️  GROQ_API_KEY not set in .env")
            print("     SEO generation will use defaults")
            return True
        
        # Test SEO generation with sample transcript
        provider = GroqProvider()
        seo_gen = SEOGenerator(provider)
        
        sample_text = "This is a sample viral clip about productivity tips."
        
        print("  🔄 Generating SEO metadata (this may take 2-5 seconds)...")
        metadata = seo_gen.generate(sample_text, context="test")
        
        if metadata:
            print(f"  ✅ SEO generated successfully")
            print(f"     Title: {metadata.get('title', 'N/A')}")
            print(f"     Tags: {', '.join(metadata.get('tags', []))}")
            return True
        else:
            print("  ⚠️  SEO generation returned empty result")
            return False
            
    except Exception as e:
        print(f"  ⚠️  SEO generation failed: {e}")
        print("     Will use defaults during actual upload")
        return True  # Non-critical failure

def test_telegram_service():
    """Test Telegram service file syntax"""
    print("\nTesting telegram_service.py syntax...")
    
    try:
        import ast
        
        service_path = ROOT_DIR / "modules" / "telegram_service.py"
        
        if not service_path.exists():
            print(f"  ❌ telegram_service.py not found")
            return False
        
        with open(service_path, 'r', encoding='utf-8') as f:
            code = f.read()
        
        # Try to parse the file
        ast.parse(code)
        print("  ✅ telegram_service.py syntax is valid")
        
        # Check for YouTube upload integration
        if "YouTubeUploader" in code:
            print("  ✅ YouTube upload integration found")
        else:
            print("  ❌ YouTube upload integration not found")
            return False
        
        if "YOUTUBE UPLOAD INTEGRATION" in code:
            print("  ✅ Upload code block found")
        else:
            print("  ⚠️  Upload code block marker not found")
        
        return True
        
    except SyntaxError as e:
        print(f"  ❌ Syntax error in telegram_service.py: {e}")
        return False
    except Exception as e:
        print(f"  ❌ Test failed: {e}")
        return False

def main():
    """Run all tests"""
    print("=" * 60)
    print("Telegram YouTube Upload Integration - Test Suite")
    print("=" * 60)
    
    results = {
        "Imports": test_imports(),
        "Config": test_config(),
        "YouTube Auth": test_youtube_auth(),
        "SEO Generator": test_seo_generator(),
        "Telegram Service": test_telegram_service()
    }
    
    print("\n" + "=" * 60)
    print("Test Results Summary")
    print("=" * 60)
    
    for test_name, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{test_name:20s}: {status}")
    
    all_passed = all(results.values())
    
    print("\n" + "=" * 60)
    if all_passed:
        print("✅ ALL TESTS PASSED")
        print("\nYou can now:")
        print("1. Run: python runner.py https://youtube.com/watch?v=VIDEO_ID")
        print("2. Wait for clip in Telegram")
        print("3. Click 'Upload to YouTube' button")
        print("4. Video will upload automatically!")
    else:
        print("⚠️  SOME TESTS FAILED")
        print("\nPlease fix the issues above before using the integration.")
        
        if not results["YouTube Auth"]:
            print("\n📌 Priority: Run authentication")
            print("   python authenticate_youtube.py")
    
    print("=" * 60)
    
    return 0 if all_passed else 1

if __name__ == "__main__":
    sys.exit(main())
