import os

path = r"d:\BMAD\runner.py"
with open(path, 'r', encoding='utf-8') as f:
    lines = f.readlines()

new_lines = []
found = False
for line in lines:
    if 'config.get("smart_v2", {}).get("enabled", False):' in line:
        found = True
        indent = line[:line.find('if')]
        new_lines.append(indent + 'v2_config = config.get("settings", {}).get("smart_v2", {})\n')
        new_lines.append(indent + 'if v2_config.get("enabled", False):\n')
    else:
        new_lines.append(line)

if found:
    with open(path, 'w', encoding='utf-8') as f:
        f.writelines(new_lines)
    print("SUCCESS: runner.py patched.")
else:
    print("FAIL: Target line not found.")
