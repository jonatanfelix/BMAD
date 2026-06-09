import sys
from pathlib import Path
import json
import logging
import time
from unittest.mock import MagicMock, patch

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

from modules.legacy.llm_provider import ViralClipDetector, ClipCandidate
from modules.legacy.viral_clip_detector_lightweight import ViralClipDetectorLightweight, RateLimitedLLM, LLMCache

# Setup logging
logging.basicConfig(level=logging.INFO)

class MockLLM:
    def __init__(self):
        self.call_count = 0
        self.last_prompt = ""

    def generate_content(self, prompt: str):
        self.call_count += 1
        self.last_prompt = prompt
        print(f"  [MockLLM] Received prompt (len={len(prompt)})")
        
        # Expecting Lightweight Prompt
        if "MANDATORY REQUIREMENTS" in prompt or "ONE-SHOT" in prompt:
             return """```json
             {
               "clips": [
                 {
                   "clip_id": 1,
                   "start_time": 10.0,
                   "end_time": 40.0,
                   "duration": 30.0,
                   "transcript_text": "Clip 1 Text",
                   "scores": {"total": 35, "hook_strength": 8, "shareability": 7},
                   "analysis": {"why_viral": "Great content", "target_platform": "tiktok"}
                 },
                 {
                   "clip_id": 2,
                   "start_time": 60.0,
                   "end_time": 90.0,
                   "duration": 30.0,
                   "transcript_text": "Clip 2 Text",
                   "scores": {"total": 28, "hook_strength": 6, "shareability": 5},
                   "analysis": {"why_viral": "Good content"}
                 }
               ]
             }
             ```"""
        elif "RE-RANKING" in prompt:
             return """```json
             {
                 "ranking": ["B", "A"],
                 "reasoning": {"first_choice": "B is better", "key_differentiator": "Hook"},
                 "final_scores": {"A": 30, "B": 38}
             }
             ```"""
        return "{}"

mock_config = {
    "prompts": {
        "base_dir": "prompts",
        "genre_map": {"default": "genre/general.txt"},
        "lightweight": {
            "all_in_one": "lightweight_clip_analyzer.txt",
            "batch_rerank": "lightweight_reranker.txt"
        }
    },
    "clip_detection": {
        "mode": "lightweight",
        "thresholds": {"minimum_total_score": 25},
        "output": {"max_clips_per_video": 3},
        "duration": {
            "min_seconds": 10, "max_seconds": 90,
            "optimal": [15, 30], "acceptable": [31, 45],
            "penalized": [46, 60], "rejected": [61, 90]
        },
        "duration_multipliers": {
            "optimal": 1.0, "acceptable": 0.85, 
            "penalized": 0.7, "rejected": 0.5
        }
    },
    "llm": {
        "rate_limit": {"enabled": True, "max_calls": 5, "window_hours": 1},
        "cache": {"enabled": True, "file": "tests/test_cache.json", "ttl_hours": 1}
    }
}

def test_lightweight_direct(tmp_path):
    print("\n=== Test 1: Direct Lightweight Class Usage ===")
    llm = MockLLM()
    # Create dummy prompt files if not exist
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    # Always write deterministic prompts for this test
    (prompts_dir / "lightweight_clip_analyzer.txt").write_text("MANDATORY REQUIREMENTS... {transcript_with_timestamps}", encoding="utf-8")
    (prompts_dir / "lightweight_reranker.txt").write_text("RE-RANKING... {clip_a_text}", encoding="utf-8")

    cfg = json.loads(json.dumps(mock_config))
    cfg["prompts"]["base_dir"] = str(prompts_dir)

    detector = ViralClipDetectorLightweight(cfg, llm)
    
    segments = [{"start": 10.0, "end": 40.0, "text": "Clip 1 Text"}, {"start": 60.0, "end": 90.0, "text": "Clip 2 Text"}]
    
    # Run
    results = detector.find_viral_clips(segments, genre='general')
    
    print(f"Calls made: {llm.call_count}")
    print(f"Result: {len(results)} clips")
    
    assert len(results) == 2
    # Check reranking happened (B came first)
    assert results[0].transcript_text == "Clip 2 Text" 
    print("✅ SUCCESS: Lightweight pipeline ran successfully (Detection + Rerank).")

def test_facade_integration(tmp_path):
    print("\n=== Test 2: Facade Integration (llm_provider.py) ===")
    llm = MockLLM()
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    (prompts_dir / "lightweight_clip_analyzer.txt").write_text("MANDATORY REQUIREMENTS... {transcript_with_timestamps}", encoding="utf-8")
    (prompts_dir / "lightweight_reranker.txt").write_text("RE-RANKING... {clip_a_text}", encoding="utf-8")

    # Config setup for facade
    facade_config = json.loads(json.dumps(mock_config))
    facade_config['clip_detection']['mode'] = 'lightweight'
    facade_config['prompts']['base_dir'] = str(prompts_dir)
    
    # Using the facade class
    detector = ViralClipDetector(facade_config, llm)
    
    segments = [{"start": 10.0, "end": 40.0, "text": "Clip 1 Text"}]
    results = detector.find_viral_clips(segments, genre='general')
    
    assert isinstance(detector, ViralClipDetector)
    assert len(results) > 0
    print("✅ SUCCESS: Facade correctly delegated to Lightweight detector.")

def test_rate_limiting():
    print("\n=== Test 3: Rate Limiting ===")
    mock_llm = MockLLM()
    limiter = RateLimitedLLM(mock_llm, max_calls=2, window_hours=1)
    
    start = time.time()
    limiter.generate_content("1")
    limiter.generate_content("2")
    print("  First 2 calls instant.")
    
    # 3rd call should wait. mocking time.sleep to run fast but verify call
    with patch('time.sleep') as mock_sleep:
        limiter.generate_content("3")
        assert mock_sleep.called
        print(f"  3rd call triggered wait (Mocked).")
    
    print("✅ SUCCESS: Rate limiting logic triggered.")

def test_caching():
    print("\n=== Test 4: Caching ===")
    cache_file = Path("tests/test_cache.json")
    if cache_file.exists(): cache_file.unlink()
    
    llm = MockLLM()
    detector = ViralClipDetectorLightweight(mock_config, llm)
    
    prompt = "Unique Prompt for Cache Test"
    
    # Manually inject into cache to test HIT
    detector.cache.set(prompt, '{"clips": []}')
    
    # Verify hit
    cached = detector.cache.get(prompt)
    assert cached == '{"clips": []}'
    print("✅ SUCCESS: Cache Set/Get working.")
    
    if cache_file.exists(): cache_file.unlink()

if __name__ == "__main__":
    test_lightweight_direct()
    test_facade_integration()
    test_rate_limiting()
    test_caching()
