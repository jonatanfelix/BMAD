
from pathlib import Path

# Simulate ROOT_DIR as current directory (outer BMAD)
ROOT_DIR = Path.cwd()

# The job ID we know exists in the shadow dir
job_id = "job_1769935362"

print(f"Testing Path Resolution for {job_id}...")

job_dir = ROOT_DIR / "runtime" / "jobs" / job_id
print(f"Primary Path: {job_dir} Exists? {job_dir.exists()}")

if not job_dir.exists():
    shadow_dir = ROOT_DIR / "BMAD" / "runtime" / "jobs" / job_id
    print(f"Shadow Path: {shadow_dir} Exists? {shadow_dir.exists()}")
    
    if shadow_dir.exists():
        print("✅ SUCCESS: Shadow Path found!")
    else:
        print("❌ FAILURE: Neither path found.")
else:
    print("WARNING: Primary path found (unexpected for this test case).")
