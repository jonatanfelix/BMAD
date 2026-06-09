
from pathlib import Path

log_path = Path(r"d:\BMAD\test_crash_2.log")
try:
    content = log_path.read_text(encoding="utf-8")
except:
    content = log_path.read_text(encoding="cp1252", errors="ignore")

lines = content.splitlines()
keywords = ["SMART PIPELINE", "Success", "Failed", "Error", "Exception", "Traceback", "moments.json", "transcribe", "segments"]

print(f"Log Size: {len(lines)} lines")
for i, line in enumerate(lines):
    if any(k in line for k in keywords):
        print(f"{i+1}: {line}")
