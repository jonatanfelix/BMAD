# Moment Selection API Documentation

## Overview
The Moment Selection system implements a 2-stage pipeline to identify viral clips from long-form video content:
1.  **Stage 1: Local Pre-Filter**: Analyze audio loudness and text density to select Top 15 candidates.
2.  **Stage 2: Gemini Ranker**: Use `gemini-1.5-flash` to analyze context and pick Top 5 viral moments.

## Components

### 1. LocalPreFilter (`modules.moment_selector.LocalPreFilter`)
Analyzes raw media cues without external API calls.

**Config:**
```yaml
prefilter:
  segment_length_sec: 30
  loudness_weight: 0.4
  density_weight: 0.6
  max_candidates: 15
```

**Methods:**
- `analyze_loudness(audio_path) -> List[float]`
- `analyze_density(transcript_words) -> List[dict]`
- `prefilter(audio_path, transcript_words) -> List[dict]`

### 2. GeminiRanker (`modules.gemini_ranker.GeminiRanker`)
AI-powered semantic analysis of candidates.

**Config:**
```yaml
gemini:
  enabled: true
  model: "gemini-flash-latest"
  retry_count: 2
  fallback_strategy: "local_ranking"
```

**Methods:**
- `rank(candidates, video_metadata) -> (moments, method)`
  - Returns `method` as "gemini" or "fallback".

## Integration Guide
Usage in `runner.py`:

```python
from modules.moment_selector import LocalPreFilter
from modules.gemini_ranker import GeminiRanker

# 1. Pre-Filter
pre = LocalPreFilter(config['prefilter'])
candidates = pre.prefilter(audio_path, words)

# 2. AI Ranker
ranker = GeminiRanker(config['gemini'], api_key)
moments, method = ranker.rank(candidates, meta)

# 3. Output
print(f"Selected: {moments[0]}")
```

## Error Handling
- **Missing Audio**: Pre-filter returns neutral scores (0.5).
- **API Failure**: GeminiRanker retries (exponential backoff) then falls back to Local score.
- **Empty Candidates**: Returns empty list, pipeline should skip.
