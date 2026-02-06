# Edge Case Testing Guide

This document outlines edge cases to test for the timestamp fix to ensure robustness across all scenarios.

## 🎯 Test Categories

### 1. **Video Length Edge Cases**

#### **Test 1.1: Very Short Videos (<5 minutes)**
**Scenario:** Video is 3 minutes long, best moment is at 1:30-2:00  
**Expected:** Stage 6 should return clips at 90-120s, NOT 0-60s  
**Command:**
```bash
python runner.py \
  --youtube_url "<3-minute video URL>" \
  --job_id test_short_video \
  --mode smart \
  --niche auto
```
**Validation:**
- Stage 4 winner should be around 90s
- Stage 6 output should match Stage 4 timestamp
- No "TIMESTAMP VALIDATION FAILED" warnings

---

#### **Test 1.2: Very Long Videos (>2 hours)**
**Scenario:** Video is 2.5 hours long, best moment is at 1:45:00-1:47:00  
**Expected:** Stage 6 should return clips at ~6300s (1:45), NOT 0-60s  
**Command:**
```bash
python runner.py \
  --youtube_url "<2+ hour video URL>" \
  --job_id test_long_video \
  --mode smart \
  --niche podcast
```
**Validation:**
- Stage 4 winner should be around 6300s
- Stage 6 output should preserve timestamps
- Cache entry should have unique `context_id`

---

### 2. **Timestamp Position Edge Cases**

#### **Test 2.1: Best Moment at Beginning (0-5 minutes)**
**Scenario:** Video is 52 minutes long, but best moment IS actually at 2:00-3:00  
**Expected:** Stage 6 should correctly return clips at 120-180s (this is the REAL best moment)  
**Why Critical:** System should not falsely flag early clips as cache collision bugs  
**Command:**
```bash
python runner.py \
  --youtube_url "<video with early viral moment>" \
  --job_id test_early_moment \
  --mode smart \
  --niche comedy
```
**Validation:**
- Stage 4 winner should be around 120-180s
- Stage 6 output should match Stage 4
- Logs should show this is intentional, not a bug

---

#### **Test 2.2: Best Moment at End (Last 5 minutes)**
**Scenario:** Video is 45 minutes long, best moment is at 40:00-41:00  
**Expected:** Stage 6 should return clips at ~2400s (40 min), NOT 0-60s  
**Command:**
```bash
python runner.py \
  --youtube_url "<video with ending climax>" \
  --job_id test_late_moment \
  --mode smart \
  --niche storytelling
```
**Validation:**
- Stage 4 winner should be around 2400s
- Stage 6 output should preserve timestamps
- No validation failures

---

### 3. **Cache Isolation Edge Cases**

#### **Test 3.1: Similar Content, Different Videos**
**Scenario:** Process 2 videos from same channel with similar topics  
**Expected:** Each video should have separate cache entries  
**Commands:**
```bash
# Video 1
python runner.py \
  --youtube_url "<video 1 URL>" \
  --job_id test_cache_video1 \
  --mode smart \
  --niche podcast

# Video 2 (same channel, similar content)
python runner.py \
  --youtube_url "<video 2 URL>" \
  --job_id test_cache_video2 \
  --mode smart \
  --niche podcast
```
**Validation:**
```bash
# Check cache isolation
python -c "
import json
cache = json.load(open('cache/llm_responses.json'))
contexts = set(e.get('context_id') for e in cache.values())
print(f'Unique contexts: {len(contexts)}')
assert 'test_cache_video1' in contexts
assert 'test_cache_video2' in contexts
"
```
- Cache should have 2 entries with different `context_id`
- Video 1 clips should not match Video 2 clips
- Both should have correct timestamps from their respective videos

---

#### **Test 3.2: Reprocessing Same Video**
**Scenario:** Process same video twice with different job_ids  
**Expected:** Both runs should produce same clips (but separate cache entries)  
**Commands:**
```bash
# First run
python runner.py \
  --youtube_url "<video URL>" \
  --job_id test_reprocess_1 \
  --mode smart \
  --niche podcast

# Second run
python runner.py \
  --youtube_url "<video URL>" \
  --job_id test_reprocess_2 \
  --mode smart \
  --niche podcast
```
**Validation:**
- Both runs should produce clips with same timestamps
- Cache should have 2 entries (one per job_id)
- Timestamps should match between both runs

---

### 4. **LLM Timestamp Validation Edge Cases**

#### **Test 4.1: LLM Returns Invalid Timestamps**
**Scenario:** Simulate LLM returning timestamps outside input range  
**Method:** Manually inspect logs for "TIMESTAMP VALIDATION FAILED"  
**Expected:** System should detect and correct invalid timestamps  
**Validation:**
```bash
# Check for validation warnings
grep "TIMESTAMP VALIDATION FAILED" runtime/jobs/*/job.log

# If found, verify system corrected to valid timestamps
grep "Correcting to first valid segment" runtime/jobs/*/job.log
```

---

#### **Test 4.2: LLM Returns Zero Timestamps**
**Scenario:** LLM returns `start_time: 0.0` when input starts at 2174s  
**Expected:** Validation should detect and fallback to first segment  
**How to Test:** Monitor production logs for this pattern  
**Alert:**
```bash
# Set up monitoring alert
grep -r "start_time.*0\.0" runtime/jobs/*/moments.json | while read match; do
  job=$(echo $match | cut -d'/' -f3)
  first_segment=$(grep "First segment:" runtime/jobs/$job/job.log | head -1)
  if [[ ! "$first_segment" =~ "start.*0\." ]]; then
    echo "WARNING: Zero timestamp detected but input didn't start at 0!"
    echo "Job: $job"
  fi
done
```

---

### 5. **Niche-Specific Edge Cases**

#### **Test 5.1: Comedy Niche (Short Clips 15-45s)**
**Scenario:** Comedy video with many short viral moments  
**Expected:** System should extract 15-45s clips, not force 60s  
**Command:**
```bash
python runner.py \
  --youtube_url "<comedy video URL>" \
  --job_id test_comedy_niche \
  --mode smart \
  --niche comedy
```
**Validation:**
- Clips should be 15-45s duration (comedy optimal)
- Timestamps should match Stage 4 winners
- Scoring should favor hook_strength + emotional_impact

---

#### **Test 5.2: Educational Niche (30-90s clips)**
**Scenario:** Tutorial video with step-by-step instructions  
**Expected:** System should extract 30-90s clips with complete thoughts  
**Command:**
```bash
python runner.py \
  --youtube_url "<educational video URL>" \
  --job_id test_educational_niche \
  --mode smart \
  --niche educational
```
**Validation:**
- Clips should be 30-90s duration
- Should contain "cara", "tips", "tutorial" keywords
- Timestamps should preserve context

---

### 6. **Concurrent Processing Edge Cases**

#### **Test 6.1: Multiple Jobs Running Simultaneously**
**Scenario:** Process 3 videos in parallel  
**Expected:** Each job should have isolated cache, no interference  
**Commands:**
```bash
# Terminal 1
python runner.py --youtube_url "<URL1>" --job_id test_concurrent_1 --mode smart --niche podcast &

# Terminal 2
python runner.py --youtube_url "<URL2>" --job_id test_concurrent_2 --mode smart --niche comedy &

# Terminal 3
python runner.py --youtube_url "<URL3>" --job_id test_concurrent_3 --mode smart --niche educational &

wait
```
**Validation:**
```bash
# Check cache has 3 entries
python -c "
import json
cache = json.load(open('cache/llm_responses.json'))
contexts = [e.get('context_id') for e in cache.values()]
print(f'Total contexts: {len(contexts)}')
print(f'Unique contexts: {len(set(contexts))}')
assert 'test_concurrent_1' in contexts
assert 'test_concurrent_2' in contexts
assert 'test_concurrent_3' in contexts
"
```

---

## 🔍 Automated Testing Script

Create `tests/test_edge_cases.py`:

```python
import subprocess
import json
import pytest
from pathlib import Path

CACHE_PATH = Path("cache/llm_responses.json")

def run_pipeline(url, job_id, niche="auto"):
    """Run pipeline and return moments.json"""
    result = subprocess.run([
        "python", "runner.py",
        "--youtube_url", url,
        "--job_id", job_id,
        "--mode", "smart",
        "--niche", niche
    ], capture_output=True, text=True)
    
    moments_path = Path(f"runtime/jobs/{job_id}/moments.json")
    if moments_path.exists():
        return json.load(open(moments_path))
    return None

def get_cache_contexts():
    """Get all context_ids from cache"""
    if CACHE_PATH.exists():
        cache = json.load(open(CACHE_PATH))
        return [e.get('context_id') for e in cache.values()]
    return []

def test_cache_isolation():
    """Test that different jobs have separate cache entries"""
    url = "https://www.youtube.com/watch?v=l8qHTPQXDrg"
    
    # Run twice with different job_ids
    run_pipeline(url, "test_isolation_1", "podcast")
    run_pipeline(url, "test_isolation_2", "podcast")
    
    contexts = get_cache_contexts()
    assert "test_isolation_1" in contexts
    assert "test_isolation_2" in contexts
    
def test_timestamp_preservation():
    """Test that timestamps are preserved from Stage 4 to Stage 6"""
    url = "https://www.youtube.com/watch?v=l8qHTPQXDrg"  # 51.8 min video
    moments = run_pipeline(url, "test_preservation", "podcast")
    
    # Check that clips are NOT from first 5 minutes
    for clip in moments:
        assert clip['start_time'] > 300 or clip['start_time'] < 60, \
            f"Clip at {clip['start_time']}s might be false positive (check if actually viral)"

def test_short_video():
    """Test that short videos work correctly"""
    # Use a 3-minute video URL
    url = "<3-minute video URL>"
    moments = run_pipeline(url, "test_short", "auto")
    
    # Clips should be within video duration
    for clip in moments:
        assert 0 <= clip['start_time'] < 180
        assert 0 <= clip['end_time'] <= 180

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
```

---

## 📊 Production Monitoring

Set up continuous monitoring:

```bash
# Create monitoring script
cat > monitor_timestamps.sh << 'EOF'
#!/bin/bash

# Check for validation failures
if grep -r "TIMESTAMP VALIDATION FAILED" runtime/jobs/*/job.log; then
  echo "⚠️  Timestamp validation failures detected!"
  exit 1
fi

# Check cache isolation
python3 << 'PYTHON'
import json
from pathlib import Path

cache_path = Path("cache/llm_responses.json")
if cache_path.exists():
    cache = json.load(open(cache_path))
    contexts = [e.get('context_id') for e in cache.values()]
    unique_contexts = len(set(contexts))
    total_contexts = len(contexts)
    
    print(f"✅ Cache health: {unique_contexts} unique contexts from {total_contexts} entries")
    
    if unique_contexts < total_contexts:
        print(f"⚠️  Warning: {total_contexts - unique_contexts} duplicate context entries")
else:
    print("✅ Cache is clean (no entries)")
PYTHON

# Check recent clips for timestamp anomalies
echo "Recent clip timestamps:"
for job in $(ls -t runtime/jobs/ | head -5); do
  moments="runtime/jobs/$job/moments.json"
  if [ -f "$moments" ]; then
    echo "Job: $job"
    python3 -c "
import json
clips = json.load(open('$moments'))
for c in clips:
    print(f\"  Clip {c['clip_id']}: {c['start_time']:.1f}s - {c['end_time']:.1f}s\")
"
  fi
done
EOF

chmod +x monitor_timestamps.sh
```

Run monitoring daily:
```bash
# Add to cron
0 9 * * * cd /path/to/BMAD && ./monitor_timestamps.sh >> logs/monitoring.log 2>&1
```

---

## 🎓 Test Results Template

Document results using this template:

```markdown
### Test: [Test Name]
**Date:** YYYY-MM-DD  
**Video:** [URL]  
**Job ID:** [job_id]  
**Duration:** [video length]

**Stage 4 Winners:**
- Winner #1: [timestamp] (score: [score])
- Winner #2: [timestamp] (score: [score])

**Stage 6 Output:**
- Clip 1: [start_time] - [end_time]
- Clip 2: [start_time] - [end_time]

**Cache Verification:**
- Context ID: [context_id]
- Cache entries: [count]
- Unique contexts: [count]

**Validation Warnings:** [None / Found]

**Result:** ✅ PASS / ❌ FAIL  
**Notes:** [Any observations]
```

---

## 🚀 Recommended Test Schedule

**Week 1 (Post-Deployment):**
- Day 1: Test 1.1, 1.2, 2.1, 2.2
- Day 3: Test 3.1, 3.2
- Day 5: Test 4.1, 5.1, 5.2
- Day 7: Review monitoring logs

**Week 2:**
- Day 1: Test 6.1 (concurrent processing)
- Day 4: Rerun all tests from Week 1
- Day 7: Production monitoring review

**Ongoing:**
- Daily monitoring script
- Weekly review of validation warnings
- Monthly cache health check

---

## 📝 Appendix: Debug Commands

**Check specific job:**
```bash
JOB_ID="test_timestamp_fix"

# Stage 4 winners
echo "=== Stage 4 Winners ==="
grep "Winner #" runtime/jobs/$JOB_ID/job.log

# Stage 6 output
echo "=== Stage 6 Output ==="
python -c "import json; clips=json.load(open('runtime/jobs/$JOB_ID/moments.json')); [print(f\"Clip {c['clip_id']}: {c['start_time']:.1f}s - {c['end_time']:.1f}s\") for c in clips]"

# Cache entry
echo "=== Cache Entry ==="
python -c "import json; cache=json.load(open('cache/llm_responses.json')); [print(f\"Context: {e.get('context_id')}, Timestamp: {e.get('timestamp')}\") for e in cache.values() if '$JOB_ID' in str(e.get('context_id', ''))]"

# Validation warnings
echo "=== Validation Warnings ==="
grep "TIMESTAMP VALIDATION" runtime/jobs/$JOB_ID/job.log
```

---

**Last Updated:** 2026-02-07  
**Status:** Ready for testing
