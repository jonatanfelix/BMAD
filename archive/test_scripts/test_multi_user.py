import sys
from pathlib import Path

# Add project root
sys.path.append(str(Path.cwd()))

def test_multi_user_config():
    print("\n🧪 Testing Multi-User Configuration Logic")
    
    try:
        from modules.youtube_uploader import YouTubeUploader
    except ImportError as e:
        print(f"❌ Import failed: {e}")
        return

    # Mock Config
    mock_config = {
        "youtube": {
            "enabled": True,
            "profiles": {
                "default": "config/default.json",
                "user_a": "config/user_a.json",
                "user_b": "config/user_b.json"
            }
        }
    }
    
    # Test 1: Default
    print("\n--- Test 1: Default Profile ---")
    u_def = YouTubeUploader(mock_config, profile="default")
    path_def = str(u_def.credentials_file).replace("\\", "/") # Normalize path sep
    print(f"   Profile: default -> Path: {path_def}")
    if "config/default.json" in path_def:
        print("   ✅ SUCCESS")
    else:
        print(f"   ❌ FAIL: Expected config/default.json")

    # Test 2: User A
    print("\n--- Test 2: User A Profile ---")
    u_a = YouTubeUploader(mock_config, profile="user_a")
    path_a = str(u_a.credentials_file).replace("\\", "/")
    print(f"   Profile: user_a -> Path: {path_a}")
    if "config/user_a.json" in path_a:
        print("   ✅ SUCCESS")
    else:
        print(f"   ❌ FAIL: Expected config/user_a.json")

    # Test 3: User B
    print("\n--- Test 3: User B Profile ---")
    u_b = YouTubeUploader(mock_config, profile="user_b")
    path_b = str(u_b.credentials_file).replace("\\", "/")
    print(f"   Profile: user_b -> Path: {path_b}")
    if "config/user_b.json" in path_b:
        print("   ✅ SUCCESS")
    else:
        print(f"   ❌ FAIL: Expected config/user_b.json")
    
    # Test 4: Switching Works?
    if path_a != path_b:
        print("\n✅ GLOBAL SUCCESS: Switching profiles changes credential paths.")
    else:
        print("\n❌ GLOBAL FAIL: Paths are identical.")

if __name__ == "__main__":
    test_multi_user_config()
