
from pathlib import Path
import json

runner_path = Path(r"d:\BMAD\runner.py")
lines = runner_path.read_text(encoding="utf-8").splitlines()

new_lines = []
skip = 0

for i, line in enumerate(lines):
    if skip > 0:
        skip -= 1
        continue
        
    stripped = line.strip()
    
    # Fix 1: Add v2_success
    if 'method_used = "smart_pipeline_v2"' in line:
        new_lines.append(line)
        # Check next few lines for existing v2_success
        has_v2_success = any('v2_success = True' in l for l in lines[i:i+10])
        if not has_v2_success:
            # Append next 2 lines (transcript_data, use_smart_mode)
            # We assume they follow immediately
            pass # We just append normally in subsequent iterations? No, let's inject it.
    elif 'use_smart_mode = False' in line:
        new_lines.append(line)
        # Check if we are in the right block (after "smart_pipeline_v2")
        # simpler: just inject it if it's not already there in the next line
        if i+1 < len(lines) and 'v2_success = True' not in lines[i+1]:
             # Get indentation from current line
             indent = line[:len(line)-len(line.lstrip())]
             new_lines.append(f"{indent}v2_success = True")
        continue

    # Fix 2: moments_data loading
    if 'moments_data = json.loads(moments_path.read_text' in line:
        indent = line[:len(line)-len(line.lstrip())]
        new_lines.append(f"{indent}moments_json = json.loads(moments_path.read_text(encoding='utf-8'))")
        new_lines.append(f"{indent}# Handle both list (old) and dict (new) formats")
        new_lines.append(f"{indent}moments_data = moments_json.get('moments', []) if isinstance(moments_json, dict) else moments_json")
        continue
        
    new_lines.append(line)

output_content = "\n".join(new_lines)
runner_path.write_text(output_content, encoding="utf-8")
print("runner.py updated via robust approach.")
