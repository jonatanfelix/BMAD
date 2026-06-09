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

    # Mock Running Job (Folder exists, not in History)
    job_dir = runtime_dir / "jobs" / "job_running_123"
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "job.log").write_text("INFO - Starting Job job_running_123: http://running.com/vid", encoding='utf-8')

    client = app.test_client()
    
    print("--- Testing /api/status ---")
    rv = client.get('/api/status')
    assert rv.status_code == 200
    data = rv.json
    
    print(f"Data: {data}")
    
    print(f"Data Running: {[r['job_id'] for r in data['running']]}")
    
    assert data['queue_count'] == 2
    assert len(data['history']) == 2
    
    # Check if our mock job is in the running list (there might be others from real runs)
    running_ids = [r['job_id'] for r in data['running']]
    assert 'job_running_123' in running_ids
    
    # Find specific entry
    mock_job = next(r for r in data['running'] if r['job_id'] == 'job_running_123')
    assert mock_job['url'] == 'http://running.com/vid'
    # Progress Check (Should contain log content)
    print(f"Progress: {mock_job.get('progress')}")
    assert "Starting Job" in mock_job.get('progress', '') or "http" in mock_job.get('progress', '')
    
    print("✅ API Endpoint works (Queue + History + Running + Progress).")
    
    # Clean up mock files? No, keep for manual inspection if needed or overwrite next time.
    
    print("--- Verifying Template ---")
    tpl = Path("ui/templates/job_form.html").read_text()
    assert "Live Dashboard" in tpl
    assert "updateDashboard" in tpl
    assert "runningTable" in tpl
    # Check for progress column logic
    assert "item.progress" in tpl
    print("✅ Template contains Dashboard & Running Table with Progress.")

if __name__ == "__main__":
    verify_dashboard_api()
