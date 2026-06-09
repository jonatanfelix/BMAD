import sys
from pathlib import Path
import pytest

# Add project root
sys.path.append(str(Path.cwd()))

def verify_form_api():
    from ui.app import app, QUEUE_FILE
    
    # Use test queue
    test_queue = Path("runtime/test_queue_api.txt")
    if test_queue.exists():
        test_queue.unlink()
        
    # Monkeypatch QUEUE_FILE in app context? 
    # Harder without dependency injection.
    # Instead, let's just use the real app logic but checking the real queue file is risky if running parallel?
    # No, we are single threaded here.
    # Actually, let's use the real QUEUE_FILE but we will clean up the test entry.
    
    client = app.test_client()
    
    # 1. Test GET /
    print("Testing GET / ...")
    rv = client.get('/')
    assert rv.status_code == 200
    assert b"BMAD Job Submission" in rv.data
    print("✓ GET /: OK")
    
    # 2. Test POST /submit
    print("\nTesting POST /submit ...")
    test_url = "https://youtu.be/test_video_2_2"
    rv = client.post('/submit', data={
        'url': test_url,
        'provider': 'groq'
    })
    
    assert rv.status_code == 200
    assert b"Job Queued!" in rv.data
    print("✓ POST /submit: OK (Response valid)")
    
    # 3. Verify Queue Side Effect
    print("\nVerifying Queue content...")
    queue_content = Path("runtime/queue.txt").read_text(encoding='utf-8')
    assert test_url in queue_content
    assert '"provider": "groq"' in queue_content
    print("✓ Queue File: Updated correctly")
    
    # Cleanup (Optional: remove the specific line? or just leave implementation details)
    # Leaving it is fine for dev environment.

if __name__ == "__main__":
    verify_form_api()
