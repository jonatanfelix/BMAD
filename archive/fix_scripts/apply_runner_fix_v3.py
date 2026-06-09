
from pathlib import Path

runner_path = Path(r"d:\BMAD\runner.py")
lines = runner_path.read_text(encoding="utf-8").splitlines()

new_lines = []
skip = 0

for i, line in enumerate(lines):
    if skip > 0:
        skip -= 1
        continue
        
    stripped = line.strip()
    
    # Fix 0: Initialize v2_success
    # Look for: method_used = "legacy"
    if stripped == 'method_used = "legacy"':
        new_lines.append(line)
        # Check if v2_success is already initialized
        if i+1 < len(lines) and 'v2_success = False' not in lines[i+1]:
            indent = line[:len(line)-len(line.lstrip())]
            new_lines.append(f"{indent}v2_success = False")
        continue

    # Fix cleanup: Remove duplicate method_used
    if stripped == 'method_used = "smart_pipeline_v2"':
        # Check if previous line was identical
        if len(new_lines) > 0 and new_lines[-1].strip() == 'method_used = "smart_pipeline_v2"':
            continue # Skip duplicate
        new_lines.append(line)
        continue

    new_lines.append(line)

output_content = "\n".join(new_lines)
runner_path.write_text(output_content, encoding="utf-8")
print("runner.py cleaned and initialized.")
