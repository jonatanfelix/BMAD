
from pathlib import Path
import json

runner_path = Path(r"d:\BMAD\runner.py")
content = runner_path.read_text(encoding="utf-8")

# Fix 1: Add v2_success = True
target1 = """                               method_used = "smart_pipeline_v2"
                               transcript_data = {"segments": [], "skip_transcription": True}
                               use_smart_mode = False # Skip V1
                               
                           else:"""
replace1 = """                               method_used = "smart_pipeline_v2"
                               transcript_data = {"segments": [], "skip_transcription": True}
                               use_smart_mode = False # Skip V1
                               v2_success = True
                               
                           else:"""

if target1 in content:
    content = content.replace(target1, replace1)
    print("Fix 1 applied.")
else:
    print("Fix 1 target not found.")

# Fix 2: Handle moments.json dict format
target2 = """                               moments_path = Path(result['moments_path'])
                               moments_data = json.loads(moments_path.read_text(encoding='utf-8'))
                               
                               for m in moments_data:"""
replace2 = """                               moments_path = Path(result['moments_path'])
                               moments_json = json.loads(moments_path.read_text(encoding='utf-8'))
                               # Handle both list (old) and dict (new) formats
                               moments_data = moments_json.get("moments", []) if isinstance(moments_json, dict) else moments_json
                               
                               for m in moments_data:"""

if target2 in content:
    content = content.replace(target2, replace2)
    print("Fix 2 applied.")
else:
    print("Fix 2 target not found.")
    
runner_path.write_text(content, encoding="utf-8")
print("runner.py updated.")
