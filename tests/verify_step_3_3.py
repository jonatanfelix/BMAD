import sys
from pathlib import Path
import json

# Add project root
sys.path.append(str(Path.cwd()))

def verify_dashboard_api():
    from ui.app import app
    
    # Setup Mock Data
    runtime_dir = Path("runtime")
    
    # Mock Queue
    q_file = runtime_dir / "queue.txt"
    q_file.write_text("http://queue.com/1 # {}\nhttp://queue.com/2 # {\"provider\":\"groq\"}")
    
    # Mock History
    h_file = runtime_dir / "history.txt"
    h_entry = json.dumps({"timestamp": "2024-01-01 10:00:00", "status": "COMPLETED", "url": "http://hist.com/1", "options": {}})
    h_file.write_text(f"{h_entry}\n{h_entry}")

    client = app.test_client()
    
    print("--- Testing /api/status ---")
    rv = client.get('/api/status')
    assert rv.status_code == 200
    data = rv.json
    
    print(f"Data: {data}")
    
    assert data['queue_count'] == 2
    assert len(data['history']) == 2
    assert data['queue'][1]['options']['provider'] == 'groq'
    
    print("✅ API Endpoint works.")
    
    # Clean up mock files? No, keep for manual inspection if needed or overwrite next time.
    
    print("--- Verifying Template ---")
    tpl = Path("ui/templates/job_form.html").read_text()
    assert "Live Dashboard" in tpl
    assert "updateDashboard" in tpl
    print("✅ Template contains Dashboard.")

if __name__ == "__main__":
    verify_dashboard_api()
