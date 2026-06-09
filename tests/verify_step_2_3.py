import sys
from pathlib import Path
import pytest

# Add project root
sys.path.append(str(Path.cwd()))

def verify_validation():
    from ui.jobstore import JobStore
    
    test_queue = Path("runtime/test_queue_val.txt")
    if test_queue.exists():
        test_queue.unlink()
        
    store = JobStore(str(test_queue))
    
    # 1. Test Valid URL
    print("Testing Valid URL...")
    try:
        store.create_job("https://www.youtube.com/watch?v=valid")
        print("✓ Valid URL accepted")
    except ValueError as e:
        print(f"❌ Valid URL rejected: {e}")
        sys.exit(1)
        
    # 2. Test Invalid URL
    print("Testing Invalid URL...")
    try:
        store.create_job("garbage_input_123")
        print("❌ Invalid URL accepted (Fail)")
        sys.exit(1)
    except ValueError as e:
        print(f"✓ Invalid URL rejected: {e}")

    # Cleanup
    if test_queue.exists():
        test_queue.unlink()

if __name__ == "__main__":
    verify_validation()
