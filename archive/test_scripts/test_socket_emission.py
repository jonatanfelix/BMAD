"""
Quick test script to verify SocketIOLogger state emission to dashboard.
Uses existing job to skip download/transcription.
"""
import sys
import time
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from modules.socket_logger import SocketIOLogger

def test_socket_emission():
    """Test socket state emission with existing job."""
    
    job_id = "job_1769403130"  # Existing job with transcript
    url = "https://www.youtube.com/watch?v=h4gURfwBr4c"
    
    print(f"🧪 Testing Socket Emission for {job_id}")
    print(f"📡 Connecting to dashboard...")
    
    # Create socket handler (will auto-detect dashboard port)
    socket_handler = SocketIOLogger(job_id)
    
    # Give it time to connect (increased for reliability)
    print(f"⏳ Waiting for connection...")
    for i in range(10):
        time.sleep(0.5)
        if socket_handler.connected:
            break
    else:
        print(f"⚠️ Connection attempt timed out after 5s")
    
    if not socket_handler.connected:
        print("❌ Socket not connected! Dashboard might not be running.")
        return False
    
    print(f"✅ Connected to dashboard")
    
    # Test 1: Emit STARTED state
    print(f"📤 Emitting STARTED state...")
    socket_handler.emit_state('STARTED', url=url)
    time.sleep(1)
    
    # Test 2: Emit progress updates
    print(f"📤 Emitting progress updates...")
    stages = [
        ("DOWNLOAD", 25),
        ("TRANSCRIBE", 50),
        ("ANALYZE", 75),
        ("RENDER", 90)
    ]
    
    for stage, progress in stages:
        socket_handler.sio.emit('worker_progress', {
            'job_id': job_id,
            'stage': stage,
            'progress': progress
        })
        print(f"   {stage}: {progress}%")
        time.sleep(0.5)
    
    # Test 3: Emit COMPLETED state
    print(f"📤 Emitting COMPLETED state...")
    socket_handler.emit_state('COMPLETED', url=url, extra={'output': 'test_output.mp4'})
    time.sleep(1)
    
    print(f"✅ All events emitted successfully!")
    print(f"🔍 Check dashboard - should show job lifecycle")
    
    # Keep alive for a bit
    time.sleep(3)
    
    # Cleanup
    socket_handler.close()
    print(f"🔌 Disconnected")
    
    return True

if __name__ == "__main__":
    try:
        success = test_socket_emission()
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n⚠️ Test interrupted")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Test failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
