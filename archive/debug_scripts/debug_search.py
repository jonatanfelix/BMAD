
import os

file_path = "runner.py"

if not os.path.exists(file_path):
    print(f"❌ File not found: {file_path}")
else:
    print(f"✅ Scanning {file_path}...")
    with open(file_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
        for i, line in enumerate(lines):
            if "safe_delete" in line:
                print(f"[Line {i+1}] {line.strip()}")
