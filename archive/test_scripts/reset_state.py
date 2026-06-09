import json
from pathlib import Path

job_dir = Path(r"c:\Users\jonatan\Downloads\autoclip.up\BMAD\BMAD\runtime\jobs\job_1769870918")
state_file = job_dir / "state.json"

if state_file.exists():
    data = json.loads(state_file.read_text(encoding='utf-8'))
    changed = False
    
    stages = data.get("stages", {})
    keys_to_reset = [k for k in stages.keys() if k.startswith("TRANSCRIBE_") or k.startswith("SUBTITLE_") or k.startswith("RENDER_")]
    
    for k in keys_to_reset:
        print(f"Resetting {k}...")
        stages.pop(k) # Remove entirely so it re-runs
        changed = True
        
    if changed:
        state_file.write_text(json.dumps(data, indent=2), encoding='utf-8')
        print("✅ State reset successfully.")
    else:
        print("No stages needed reset.")
else:
    print("❌ state.json not found.")
