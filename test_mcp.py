import sys
from pathlib import Path
import os
import json

# Setup env variables manually just in case
os.environ["BMAD_RUNTIME_JOBS"] = r"D:\BMAD\runtime\jobs"
sys.path.append(r"d:\BMAD")

try:
    import bmad_mcp_server
except ImportError as e:
    print(f"Failed to import: {e}")
    sys.exit(1)

def test_all():
    print("\n" + "="*50)
    print("1. Testing bmad_list_jobs(limit=3)...")
    try:
        jobs_response = bmad_mcp_server.bmad_list_jobs(limit=3)
        print("Result:", json.dumps(jobs_response, indent=2))
        test_job_id = None
        if jobs_response.get("jobs"):
            test_job_id = jobs_response["jobs"][0]["job_id"]
    except Exception as e:
        print("Exception:", e)
        test_job_id = None

    if test_job_id:
        print("\n" + "="*50)
        print(f"Using test job_id: {test_job_id}")
        
        print("\n2. Testing bmad_get_job_status...")
        try:
            status = bmad_mcp_server.bmad_get_job_status(test_job_id)
            print("Status result:", status.get('state', {}).get('status', 'Unknown'))
            print("Full state keys:", list(status.get('state', {}).keys()))
        except Exception as e:
            print("Exception:", e)
            
        print("\n" + "="*50)
        print("3. Testing bmad_get_moments...")
        try:
            moments = bmad_mcp_server.bmad_get_moments(test_job_id)
            m_list = moments.get('moments', [])
            print(f"Found {len(m_list) if m_list else 0} moments in this job.")
        except Exception as e:
            print("Exception:", e)
            
        print("\n" + "="*50)
        print("4. Testing bmad_get_outputs...")
        try:
            outputs = bmad_mcp_server.bmad_get_outputs(test_job_id)
            print("Outputs keys:", list(outputs.keys()))
            print(f"Output MP4s: {len(outputs.get('outputs', []))}")
            print(f"Clipped MP4s: {len(outputs.get('clips', []))}")
            print(f"Subtitles: {len(outputs.get('subs', []))}")
        except Exception as e:
            print("Exception:", e)
            
        print("\n" + "="*50)
        print("5. Testing bmad_tail_log(lines=5)...")
        try:
            tail = bmad_mcp_server.bmad_tail_log(test_job_id, lines=5)
            log_path = tail.get("log_path")
            if log_path:
                print(f"Reading log: {Path(log_path).name}")
                print("--- Tail ---")
                print(tail.get("tail"))
                print("-------------")
            else:
                 print("Result:", tail)
        except Exception as e:
            print("Exception:", e)
    else:
        print("\nSkipping 2-5 because no valid jobs were found to query.")

    print("\n" + "="*50)
    print("6. Testing bmad_submit_job (Checks Web Dashboard connection)...")
    try:
        # Kita panggil URL palsu untuk ngetes response API (kalo jalan bakal return job_id)
        res = bmad_mcp_server.bmad_submit_job("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        print("Submit Result:")
        print(json.dumps(res, indent=2))
    except Exception as e:
        print("Exception:", e)

if __name__ == "__main__":
    test_all()
