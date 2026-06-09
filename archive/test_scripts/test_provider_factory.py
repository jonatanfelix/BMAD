import sys
import os
from pathlib import Path

# Add project root
sys.path.append(str(Path.cwd()))

def test_factory():
    print("--- Testing get_provider Factory ---")
    try:
        from modules.legacy.llm_provider import get_provider, LocalProvider
        print("✅ Import successful")
    except ImportError as e:
        print(f"❌ Import failed: {e}")
        return

    config = {"moment_selection": {"provider": "local"}}
    
    print(f"Requesting provider for: {config}")
    try:
        provider = get_provider(config)
        print(f"✅ Provider obtained: {type(provider).__name__}")
        
        if isinstance(provider, LocalProvider):
             print("✅ Correct type (LocalProvider)")
        else:
             print(f"❌ Incorrect type: {type(provider)}")
             
        # Test method
        print("Testing get_ranked_moments...")
        candidates = [{"id": 1, "transcript": "Amazing viral video wow", "start": 0, "end": 10}]
        ranked = provider.get_ranked_moments(candidates, {})
        print(f"✅ Result: {ranked}")
        
    except Exception as e:
        print(f"❌ Factory failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_factory()
