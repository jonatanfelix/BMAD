import sys
from pathlib import Path
import json
import logging

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

from modules.legacy.llm_provider import ViralClipDetector, ClipCandidate

# Mock LLM Client
class MockLLM:
    def __init__(self):
        self.call_count = 0

    def generate_content(self, prompt: str):
        self.call_count += 1
        print(f"  [MockLLM] Received prompt (len={len(prompt)})")
        
        # Stage 1: Candidate Detection
        if "master_clip_analyzer.txt" in prompt or "OBJECTIVE:" in prompt:
            print("  [MockLLM] Returning Candidates...")
            return """```json
            {
              "candidates": [
                {
                  "clip_id": 1,
                  "start_time": 10.0,
                  "end_time": 40.0,
                  "duration": 30.0,
                  "transcript_text": "This is a perfect viral clip. Ideally 30 seconds.",
                  "scores": {
                    "hook_strength": 8, "shareability": 7, "coherence": 9, "platform_fit": 10, "total": 34
                  },
                  "reasoning": {"why_viral": "Perfect duration and content"}
                },
                {
                  "clip_id": 2,
                  "start_time": 100.0,
                  "end_time": 155.0,
                  "duration": 55.0,
                  "transcript_text": "This clip is a bit long, so it should be penalized.",
                  "scores": {
                    "hook_strength": 7, "shareability": 6, "coherence": 8, "platform_fit": 5, "total": 26
                  },
                  "reasoning": {"why_viral": "Good content but long"}
                },
                 {
                  "clip_id": 3,
                  "start_time": 200.0,
                  "end_time": 220.0,
                  "duration": 20.0,
                  "transcript_text": "Weak hook clip.",
                  "scores": {
                    "hook_strength": 2, "shareability": 2, "coherence": 5, "platform_fit": 8, "total": 20
                  },
                  "reasoning": {"why_viral": "Should be filtered by hook check"}
                }
              ]
            }
            ```"""
        
        # Stage 2: Hook Validator
        if "HOOK STRENGTH" in prompt:
            print("  [MockLLM] Validating Hook...")
            if "Weak hook clip" in prompt:
                 return '{"hook_score": 4, "tier": "weak", "verdict": "REJECT"}'
            return '{"hook_score": 8, "tier": "excellent", "verdict": "ACCEPT"}'
            
        # Stage 3: Shareability
        if "SHAREABILITY" in prompt:
            print("  [MockLLM] Checking Shareability...")
            return '{"trigger_count": 5, "share_score": "HIGH"}'
            
        return "{}"

# Mock Config
mock_config = {
    "prompts": {
        "base_dir": "prompts",
        "genre_map": {"default": "genre/general.txt"}
    },
    "clip_detection": {
        "thresholds": {"minimum_total_score": 20, "minimum_hook_score": 6},
        "output": {"max_clips_per_video": 5},
        "duration": {
            "optimal": [15, 30],
            "acceptable": [31, 45],
            "penalized": [46, 60],
            "rejected": [61, 90]
        },
        "duration_multipliers": {
            "optimal": 1.0,
            "acceptable": 0.85,
            "penalized": 0.7,
            "rejected": 0.5
        }
    }
}

def test_pipeline():
    print("=== Testing ViralClipDetector Logic ===")
    
    # Setup
    llm = MockLLM()
    # Use deterministic prompts in a temp dir so the mock triggers reliably
    import tempfile
    from pathlib import Path as _P

    tmpd = _P(tempfile.mkdtemp())
    (tmpd / "master_clip_analyzer.txt").write_text("OBJECTIVE: test", encoding="utf-8")
    (tmpd / "hook_validator.txt").write_text("HOOK STRENGTH {hook_text}", encoding="utf-8")
    (tmpd / "shareability_checker.txt").write_text("SHAREABILITY {clip_text}", encoding="utf-8")
    (tmpd / "master_clip_analyzer_lightweight.txt").write_text("OBJECTIVE: lw", encoding="utf-8")

    cfg = json.loads(json.dumps(mock_config))
    cfg["prompts"]["base_dir"] = str(tmpd)
    cfg["clip_detection"]["mode"] = "standard"
    detector = ViralClipDetector(cfg, llm)
    
    # Fake Segments
    segments = [
        {"start": 10.0, "end": 40.0, "text": "This is a perfect viral clip."},
        {"start": 100.0, "end": 155.0, "text": "This clip is a bit long."}
    ]
    
    # Run
    results = detector.find_viral_clips(segments, genre='general')
    
    # Verify
    print(f"\nResult: {len(results)} clips returned")
    
    # Clip 1 should be Top (Optimal Duration)
    c1 = results[0]
    print(f"Top Clip 1: Duration={c1.duration}s, Final Score={c1.scores['final_score']}")
    assert c1.clip_id == 1
    assert c1.scores['duration_multiplier'] == 1.0
    
    # Clip 2 should be penalized (55s)
    if len(results) > 1:
        c2 = results[1]
        print(f"Clip 2: Duration={c2.duration}s, Final Score={c2.scores['final_score']}")
        assert c2.clip_id == 2
        assert c2.scores['duration_multiplier'] == 0.7
    
    # Clip 3 (Weak hook) should have been filtered out in Stage 2
    ids = [c.clip_id for c in results]
    if 3 in ids:
        print("❌ FAILED: Clip 3 (Weak Hook) was not filtered!")
    else:
        print("✅ SUCCESS: Clip 3 correctly filtered by Hook Validator.")

    if c1.scores['final_score'] > c2.scores['final_score']:
        print("✅ SUCCESS: Optimal duration clip outranked penalized clip.")
    else:
        print("❌ FAILED: Scoring logic incorrect.")

if __name__ == "__main__":
    test_pipeline()
