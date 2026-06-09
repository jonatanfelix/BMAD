import sys
from pathlib import Path

# Add project root
sys.path.append(str(Path.cwd()))

def test_module():
    print("--- Testing YouTube Uploader Module ---")
    
    try:
        from modules.youtube_uploader import YouTubeUploader, generate_seo_metadata
        print("✅ Import successful")
    except ImportError as e:
        print(f"❌ Import failed: {e}")
        return

    # Mock Config but pointing to REAL paths
    config = {
        "settings": {
            "youtube": {
                "client_secret_path": "config/client_secret.json",
                "credentials_path": "config/youtube_credentials.json"
            }
        },
        "youtube": {
            "enabled": True
        }
    }
    
    # Test Class Init
    try:
        uploader = YouTubeUploader(config)
        print("✅ YouTubeUploader initialized")
        print(f"   Configured: {uploader.is_configured()} (path: {uploader.client_secret_file})")
        print(f"   Authenticated: {uploader.is_authenticated()}")
    except Exception as e:
        print(f"❌ Initialization failed: {e}")

    # Test SEO Fallback (since we don't have a real LLM provider mock easily handy)
    print("\n--- Testing SEO Metadata (Fallback) ---")
    class MockProvider:
        pass # No client/model
        
    seo = generate_seo_metadata(MockProvider(), "Test Clip", "This is a viral hook about amazing things.")
    print(f"✅ SEO Result: {seo}")
    
    if "title" in seo and "description" in seo:
        print("✅ Structure valid")
    else:
        print("❌ Invalid structure")

if __name__ == "__main__":
    test_module()
