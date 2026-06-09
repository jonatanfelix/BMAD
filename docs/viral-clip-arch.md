# Viral Clip Pipeline – Context‑Aware Architecture

> **Mode:** Lightweight, context‑aware, Groq/Grok free‑tier friendly  
> **Goal:** Auto-generate viral-ready clips from any long video (podcast, tutorial, interview, etc.) using genre-aware duration and multi-factor scoring.

---

## 1. Goals & Design Principles

### 1.1 Primary Goals

- Extract **3–5 high‑quality clips** per video, not just “one best guess”.
- Optimize for **viral potential**:
  - Strong hook
  - Shareability triggers
  - Platform fit
- Respect **content context**:
  - Comedy vs educational vs story vs tutorial ≠ same ideal duration.

### 1.2 Constraints

- **LLM limit:** Grok free tier (±25 calls / 2 hours).
- Must be:
  - **API‑efficient** → max ~2 LLM calls per video.
  - **Config‑driven** → no code edits for tuning.
  - **Prompt‑driven** → behavior controlled by `.txt` files.

### 1.3 Core Design Choices

- **Pipeline:** 2‑stage, lightweight
  - Stage 1: All‑in‑one detection (hook + shareability + genre + duration)
  - Stage 2: Batch re‑ranking (top 3 only)
- **Context-aware duration:**
  - Detect **genre first**, then apply **genre‑specific duration windows**.
- **Scoring:** Combined:
  - Hook strength
  - Shareability
  - Coherence
  - Platform/genre‑fit
- **Non‑destructive:** Tuning via:
  - `config/app_config.yaml`
  - `prompts/*.txt` only

---

## 2. File & Module Layout

```text
BMAD/
├── config/
│   └── app_config.yaml                # All runtime config
├── prompts/
│   ├── lightweight_clip_analyzer.txt  # Stage 1 prompt (genre-aware)
│   ├── lightweight_reranker.txt       # Stage 2 prompt (batch ranking)
│   └── genre/
│       ├── comedy.txt
│       ├── educational.txt
│       ├── interview.txt
│       └── general.txt
├── modules/
│   └── viral_clip_detector_lightweight.py  # Main detector (this doc)
├── cache/
│   └── llm_responses.json             # LLM response cache (auto-created)
└── tests/
    └── test_lightweight_pipeline.py   # Basic sanity tests
```

---

## 3. Configuration (`config/app_config.yaml`)

### 3.1 Clip Detection Block

```yaml
clip_detection:
  mode: "lightweight"   # "lightweight" | (future: "full_pipeline")

  # Context-aware duration by genre
  duration_by_genre:
    comedy:
      optimal: [15, 34]      # Ideal window
      acceptable: [35, 45]   # Still okay
      reason: "Quick punchlines, high replay value"

    educational:
      optimal: [45, 90]
      acceptable: [91, 120]
      reason: "Concept explanation requires time"

    storytelling:
      optimal: [45, 90]
      acceptable: [91, 120]
      reason: "Narrative arc needs setup + payoff"

    trending:
      optimal: [15, 30]
      acceptable: [31, 45]
      reason: "Hook speed + trend participation"

    interview:
      optimal: [30, 60]
      acceptable: [61, 90]
      reason: "Q&A exchange needs minimal context"

    tutorial:
      optimal: [60, 120]
      acceptable: [121, 180]
      reason: "Step-by-step instructions"

    default:
      optimal: [20, 45]
      acceptable: [46, 60]
      reason: "Safe middle ground when genre unclear"

  thresholds:
    minimum_total_score: 25   # Out of 40, for Stage 1 inclusion
    minimum_hook_score: 6     # Out of 10 (weak hooks auto-reject in prompt)
    minimum_shareability: 3   # Triggers count (0–8), enforced in prompt

  output:
    max_clips_per_video: 3    # Top N clips returned/saved
    min_clips_per_video: 1

  # How aggressively duration affects final score
  duration_multipliers:
    optimal: 1.0      # Perfect range
    acceptable: 0.9    # Slight penalty
    penalized: 0.7     # Out-of-range but still allowed (e.g., too long/short)
```

### 3.2 LLM Block

```yaml
llm:
  provider: "grok"    # or "groq", etc.
  tier: "free"

  rate_limit:
    enabled: true
    max_calls: 25       # Grok free-tier spec
    window_hours: 2
    queue_when_limited: true   # Sleep when limit hit, don't crash

  cache:
    enabled: true
    file: "cache/llm_responses.json"
    ttl_hours: 24       # Avoid re-paying same prompt for 24h
```

### 3.3 Prompts Block

```yaml
prompts:
  base_dir: "prompts"

  lightweight:
    all_in_one: "lightweight_clip_analyzer.txt"
    batch_rerank: "lightweight_reranker.txt"

  genre_map:
    comedy: "genre/comedy.txt"
    educational: "genre/educational.txt"
    interview: "genre/interview.txt"
    default: "genre/general.txt"
```

---

## 4. Stage 1 – Lightweight All‑in‑One Analyzer Prompt

**File:** `prompts/lightweight_clip_analyzer.txt`  
**Role:** Single LLM call that does:

- Genre detection
- Hook detection
- Shareability evaluation
- Coherence eval
- Duration suggestion (based on genre)
- Returns 3–5 fully scored candidates

### 4.1 Core Logic (High-Level)

- **Step 1:** Detect primary genre from transcript (`detected_genre`)
- **Step 2:** Apply **genre-specific duration rules**:
  - Comedy: target 15–34s
  - Educational: 45–90s
  - Storytelling: 45–90s
  - Trending: 15–30s
  - Tutorial: 60–120s
- **Step 3:** For each candidate clip:
  - Must:
    - Start with **strong hook** (≥6/10)
    - Contain ≥3 shareability triggers
    - Be a complete micro‑narrative for that genre
  - Duration must fall into `optimal` or `acceptable` window for **that genre**.
- **Step 4:** Output JSON:
  - `detected_genre`, `genre_confidence`
  - `clips[]` with timestamps, duration, scores, analysis
  - `rejection_reasons[]`

### 4.2 Required Output Shape

```json
{
  "detected_genre": "comedy|educational|storytelling|trending|interview|tutorial",
  "genre_confidence": "high|medium|low",
  "clips": [
    {
      "clip_id": 1,
      "start_time": 125.5,
      "end_time": 160.5,
      "duration": 35.0,
      "transcript_text": "…",
      "scores": {
        "hook_strength": 8,
        "shareability": 7,
        "coherence": 9,
        "platform_fit": 8,
        "total": 32
      },
      "analysis": {
        "genre": "educational",
        "hook_type": "question|bold_claim|pattern_interrupt|story_opening",
        "share_triggers": ["surprise", "utility", "quotable"],
        "why_viral": "Challenges common belief and provides actionable test",
        "best_one_liner": "If 40% say yes, you have product-market fit.",
        "target_platform": "tiktok|reels|shorts",
        "duration_justification": "Explains full concept and test in 75 seconds"
      }
    }
  ],
  "total_found": 3,
  "rejection_reasons": [
    "Removed long segments >180s that dilute retention",
    "Rejected weak hooks with generic openings"
  ]
}
```

**Tuning behavior** = edit this prompt, not code.

---

## 5. Stage 2 – Batch Re‑Ranker Prompt

**File:** `prompts/lightweight_reranker.txt`  
**Role:** Given top 2–3 candidates from Stage 1, re-rank them considering:

- Predicted completion rate (duration vs genre)
- Viral potential (share triggers)
- Hook impact
- Platform fit

### 5.1 Input Concept

Detector fills:

- `{clip_a_duration}`, `{clip_a_text}`, `{clip_a_hook}`, `{clip_a_share}`, `{clip_a_total}`, `{clip_a_triggers}`
- Same for B, C.

LLM returns:

```json
{
  "ranking": ["A", "C", "B"],
  "reasoning": {
    "first_choice": "Clip A has strongest hook and ideal 24s duration for comedy.",
    "key_differentiator": "Shorter, punchier, more quotable.",
    "completion_rate_prediction": {
      "A": "82%",
      "B": "63%",
      "C": "71%"
    },
    "posting_strategy": "Post A first, then C next day, use B as filler."
  },
  "final_scores": {
    "A": 38,
    "B": 30,
    "C": 34
  }
}
```

The detector then maps `A/B/C` back to actual candidates and updates `final_score`.

---

## 6. ViralClipDetectorLightweight – Code Contract

**File:** `modules/viral_clip_detector_lightweight.py`

### 6.1 Dataclass

```python
@dataclass
class ClipCandidate:
    clip_id: int
    start_time: float
    end_time: float
    duration: float
    transcript_text: str
    scores: Dict[str, float]       # hook_strength, shareability, coherence, platform_fit, total, etc.
    analysis: Dict[str, any]       # genre, share_triggers, why_viral, etc.
    final_score: Optional[float] = None
    rank: Optional[int] = None
```

### 6.2 Public API

```python
detector = ViralClipDetectorLightweight(config, llm_client)

clips: List[ClipCandidate] = detector.find_viral_clips(
    transcript_segments=whisper_segments,
    genre="default"  # or override if you know it
)
```

`whisper_segments` shape:

```python
[
  {"start": 10.0, "end": 15.3, "text": "…"},
  {"start": 15.3, "end": 21.7, "text": "…"},
  ...
]
```

### 6.3 Stages Inside `find_viral_clips`

1. **Stage 1:** `_stage1_hook_detection`
   - Format transcript into `[start-end] text` lines.
   - Build prompt (add genre-specific guidance if any).
   - Use cache (if enabled).
   - Call LLM (or pull from cache).
   - Parse JSON → `ClipCandidate[]`.
   - Filter: `scores.total >= minimum_total_score`.
   - Sort descending by `scores.total`.

2. **Stage 2:** `_stage2_batch_rerank`
   - Take up to 3 best candidates.
   - Build rerank prompt with A/B/C mapping.
   - Cache check → LLM call.
   - Parse `ranking` + `final_scores`.
   - Update `clip.rank` and `clip.final_score`.

3. **Duration weighting:** `_apply_duration_multipliers`
   - For each `clip`:
     - Determine `genre = clip.analysis["genre"] or "default"`.
     - Read `duration_by_genre[genre].optimal` / `acceptable`.
     - Decide multiplier:
       - In optimal → `1.0`
       - In acceptable → `0.9`
       - Else → `0.7`
     - `clip.final_score = (clip.final_score or scores.total) * multiplier`
     - Attach `duration_zone`, `duration_multiplier`.
   - Sort again by `final_score`.

4. **Return top N:**
   - `max_clips_per_video` from config.

---

## 7. Rate Limiting & Caching

### 7.1 RateLimitedLLM

- Tracks timestamps of recent calls.
- If `len(recent_calls) >= max_calls`:
  - Sleep until window resets (`oldest_call + window_hours`).
- Wraps underlying `llm_client.generate(prompt: str) -> str`.

### 7.2 LLMCache

- Key = `md5(prompt)`.
- Value = `{ response, timestamp }`.
- On `get(prompt)`:
  - If entry exists and not expired (`now - timestamp < ttl`): return cached string.
  - Else: `None`.
- On `set(prompt, response)`:
  - Writes to `cache/llm_responses.json`.

**Effect:**  
For repeated videos or same transcript/prompt, Stage 1 & Stage 2 often hit cache → **0 API calls** for re-runs.

---

## 8. Integration Example

### 8.1 High-Level Runner

```python
from modules.viral_clip_detector_lightweight import ViralClipDetectorLightweight

def process_video_for_clips(video_path: str, config: dict, llm_client):
    # 1) Transcription
    segments = transcribe_video_to_segments(video_path)  # your existing pipeline

    # 2) Viral clip detection
    detector = ViralClipDetectorLightweight(config, llm_client)
    clips = detector.find_viral_clips(segments, genre="default")

    if not clips:
        print("No viral-worthy clips detected.")
        return

    # 3) Boundary refinement (optional: snap to segment boundaries)
    for clip in clips:
        refine_clip_boundaries(clip, segments)

    # 4) Extract actual media using ffmpeg/whatever
    for clip in clips:
        out_path = export_clip(
            video_path,
            clip.start_time,
            clip.end_time,
            f"output/clip_{clip.clip_id}_score{clip.final_score:.0f}.mp4"
        )
        save_clip_metadata(clip, out_path)
```

---

## 9. Testing Strategy

### 9.1 Unit-Level

- **Prompt loading:**
  - Ensure all prompt files exist and contain key phrases.
- **JSON parsing:**
  - Simulate valid/invalid JSON response, confirm `_parse_json_response` handles both raw JSON and ```json blocks.
- **Duration logic:**
  - Feed `ClipCandidate`s with different durations and genres, assert multipliers.

### 9.2 Integration-Level

- Use a **known YouTube video**:
  - E.g. `test_job_context_aware_01` with `https://www.youtube.com/watch?v=I0RkuBBi0a8`
- Validate:
  - `detected_genre` matches expectation.
  - Clip durations fall inside `duration_by_genre[genre].optimal/acceptable`.
  - Hook scores and share triggers look sane in logs.
  - Top clip feels like “beneran bisa viral” when watched.

---

## 10. How to Tune Without Touching Code

1. **Adjust aggressiveness of scoring:**
   - `minimum_total_score` → raise/lower inclusion threshold.
   - `duration_multipliers` → make length more/less important.

2. **Change genre behavior:**
   - Edit `duration_by_genre` optimal/acceptable ranges.
   - Update `prompts/genre/*.txt` to bias hook types or tone.

3. **Change “personality” of clips:**
   - In `lightweight_clip_analyzer.txt`, modify:
     - Priority of triggers (e.g., emphasize “contradiction” for your brand).
     - Preferred hook types (questions vs bold claims).

4. **Balance volume vs quality:**
   - `max_clips_per_video` (3 → 5).
   - `minimum_total_score` (25 → 28 for stricter filter).

---

This file is the **single source of truth** for the context-aware viral clipper architecture:

- High-level reasoning
- Config schema
- Prompt contracts
- Detector behavior
- Tuning knobs
