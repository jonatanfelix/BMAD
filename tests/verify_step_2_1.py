import sys
from pathlib import Path
import json

# Add project root
sys.path.append(str(Path.cwd()))

def verify_ui_components():
    # 1. Test JobStore
    from ui.jobstore import JobStore
    
    test_queue = Path("runtime/test_queue.txt")
    if test_queue.exists():
        test_queue.unlink()
        
    store = JobStore(str(test_queue))
    
    # Test Create Job with options
    url = "http://test.com/video"
    options = {"provider": "groq", "custom_param": 123}
    store.create_job(url, options)
    
    # Verify content
    content = test_queue.read_text().strip()
    lines = content.splitlines()
    last_line = lines[-1]
    
    print(f"Queue Line: {last_line}")
    assert url in last_line
    assert json.dumps(options) in last_line
    print("✓ JobStore: Options storage verified.")
    
    # Clean up
    if test_queue.exists():
        test_queue.unlink()

    # 2. Test HTML Existence
    html_path = Path("ui/templates/job_form.html")
    assert html_path.exists()
    assert "LLM Provider" in html_path.read_text()
    print("✓ HTML: Template verified.")

if __name__ == "__main__":
    verify_ui_components()
