# Selection Feedback Design

## Purpose
Add a bounded context that learns from uploaded-video outcomes and feeds that knowledge back into shortlist quality, without bloating `runner.py` or tightly coupling BMAD core logic to YouTube APIs.

## Goals
- Persist normalized outcome metrics for uploaded clips.
- Classify uploaded clips into simple outcome labels (`winner`, `neutral`, `loser`).
- Recommend bounded score/weight adjustments instead of hard overwrites.
- Consolidate broad-audience and low-context evaluation into reusable policy logic.
- Reuse the `packaging_v2` ports/adapters style instead of inventing a new pattern.

## Bounded Contexts

### Existing Contexts
- `Content Selection`
  - shortlist candidates from transcript/source content.
- `Packaging`
  - generate hooks/title/description/tags.
- `Publishing`
  - schedule, quota, upload, auth.

### New Context
- `Selection Feedback`
  - collect post-publish performance snapshots.
  - normalize outcome labels.
  - evaluate audience fit / low-context risk.
  - recommend weight updates back to selection.

## Proposed Directory Structure

```text
modules/
  selection_feedback/
    orchestrator.py
    domain/
      entities/
        clip_outcome.py
        performance_snapshot.py
        weight_recommendation.py
      value_objects/
        audience_fit_score.py
        outcome_label.py
        evaluation_reason.py
      ports/
        performance_metrics_port.py
        feedback_repository_port.py
        weight_store_port.py
        state_port.py
    use_cases/
      collect_video_metrics.py
      classify_clip_outcome.py
      evaluate_audience_fit.py
      recommend_weight_updates.py
    adapters/
      youtube_metrics_adapter.py
      sqlite_feedback_repository.py
      sqlite_weight_store.py
      state_manager_adapter.py
```

## Domain Model

### Entity: `PerformanceSnapshot`
- Represents a single observation of a published clip at a point in time.
- Fields:
  - `upload_id`
  - `job_id`
  - `clip_no`
  - `youtube_video_id`
  - `observed_at`
  - `published_at`
  - `age_hours`
  - `views`
  - `likes`
  - `comments`
  - `view_velocity_per_hour`
  - `engagement_rate`

### Entity: `ClipOutcome`
- Represents the normalized business interpretation of clip performance.
- Fields:
  - `upload_id`
  - `label` (`winner`, `neutral`, `loser`, `insufficient_data`)
  - `confidence`
  - `reasons`
  - `baseline_date`
  - `baseline_target`
  - `baseline_percentile`

### Entity: `WeightRecommendation`
- Represents a bounded suggestion, not an immediate mutation.
- Fields:
  - `scope` (`global`, `niche:finance`, `niche:podcast`, etc.)
  - `dimension` (`broad_audience`, `low_context_penalty`, `social_tension`, `early_payoff`, `humor`, `technical_penalty`)
  - `direction` (`increase`, `decrease`)
  - `delta`
  - `reason`
  - `sample_size`

### Value Object: `AudienceFitScore`
- One reusable evaluation result for pre-publish clip comprehension.
- Fields:
  - `broad_audience_score` (0..1)
  - `low_context_risk` (0..1)
  - `inside_joke_risk` (0..1)
  - `humor_score` (0..1, optional by niche)
  - `reasons` (list[str])

### Value Object: `OutcomeLabel`
- Enum-like values:
  - `winner`
  - `neutral`
  - `loser`
  - `insufficient_data`

## Reusable Policy: `AudienceFitPolicy`

### Responsibility
Produce one coherent decision from signals that are currently scattered across:
- `candidate_scorer`
- `transcript_pre_render_grade`
- `upload_title_gate`
- `hook_validator`
- `upload_quality_gate`

### Inputs
- source title
- candidate title
- transcript excerpt
- niche
- optional hook text

### Outputs
- `AudienceFitScore`

### Core Signals
- `broad_audience_score`
  - Is the payoff understandable by an awam viewer?
  - Does the clip express a clear risk, mistake, warning, comparison, or consequence?
- `low_context_risk`
  - Does the clip require earlier conversation context to make sense?
- `inside_joke_risk`
  - Does the clip rely on private references, incomplete banter, or speaker-known context?
- `humor_score`
  - Only used strongly for humor/comedy/social-reaction niches.

### Suggested Rule Shape
- hard block if:
  - `low_context_risk >= 0.80`, or
  - `inside_joke_risk >= 0.75`
- shortlist bonus if:
  - `broad_audience_score >= 0.70`
- humor bonus only when niche in `{comedy, storytelling, interview, podcast}` and broad score is already acceptable.

## DB Schema Proposal

### Table: `upload_performance_snapshots`
Stores time-series observations.

```sql
CREATE TABLE IF NOT EXISTS upload_performance_snapshots (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    upload_id INTEGER NOT NULL,
    job_id TEXT NOT NULL,
    clip_no INTEGER NOT NULL,
    youtube_video_id TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    published_at TEXT,
    age_hours REAL,
    views INTEGER DEFAULT 0,
    likes INTEGER DEFAULT 0,
    comments INTEGER DEFAULT 0,
    view_velocity_per_hour REAL DEFAULT 0,
    engagement_rate REAL DEFAULT 0,
    FOREIGN KEY (upload_id) REFERENCES uploads(upload_id)
);
```

### Table: `upload_outcomes`
Stores normalized labels.

```sql
CREATE TABLE IF NOT EXISTS upload_outcomes (
    upload_id INTEGER PRIMARY KEY,
    job_id TEXT NOT NULL,
    clip_no INTEGER NOT NULL,
    youtube_video_id TEXT NOT NULL,
    label TEXT NOT NULL,
    confidence REAL DEFAULT 0,
    baseline_percentile REAL DEFAULT 0,
    reason TEXT,
    classified_at TEXT NOT NULL,
    FOREIGN KEY (upload_id) REFERENCES uploads(upload_id)
);
```

### Table: `selection_weight_recommendations`
Stores bounded recommendations before they become active config.

```sql
CREATE TABLE IF NOT EXISTS selection_weight_recommendations (
    recommendation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope TEXT NOT NULL,
    dimension TEXT NOT NULL,
    direction TEXT NOT NULL,
    delta REAL NOT NULL,
    reason TEXT,
    sample_size INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    status TEXT DEFAULT 'PENDING'
);
```

### Optional Table: `selection_weights`
Stores the currently active applied weights.

```sql
CREATE TABLE IF NOT EXISTS selection_weights (
    scope TEXT NOT NULL,
    dimension TEXT NOT NULL,
    value REAL NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (scope, dimension)
);
```

## Use Cases

### `CollectVideoMetricsUseCase`
- Input: `upload_id`, `youtube_video_id`
- Port: `PerformanceMetricsPort`
- Output: persist one `PerformanceSnapshot`

### `EvaluateAudienceFitUseCase`
- Input: source title, candidate title, transcript, niche, hook
- Output: `AudienceFitScore`
- Consumer: shortlist and pre-render stages

### `ClassifyClipOutcomeUseCase`
- Input: latest snapshots for an upload + same-day baseline
- Output: `ClipOutcome`
- Rule examples:
  - `winner` if view velocity percentile >= 0.8 after minimum age window
  - `loser` if percentile <= 0.3 after minimum age window
  - otherwise `neutral`

### `RecommendWeightUpdatesUseCase`
- Input: batch of labeled outcomes + pre-publish feature history
- Output: bounded `WeightRecommendation` rows
- Example constraints:
  - max absolute delta per run: `0.03`
  - minimum sample size per scope: `10`
  - never update more than one dimension aggressively in a single run

## Ports and Adapters

### `PerformanceMetricsPort`
- `fetch_video_metrics(youtube_video_id: str) -> PerformanceSnapshotRaw`
- initial adapter: YouTube Data API statistics reader

### `FeedbackRepositoryPort`
- save snapshot
- list snapshots by upload
- save outcome
- list outcomes by scope/date/niche

### `WeightStorePort`
- get active weights for scope
- save recommendation
- apply approved recommendation

## Integration Points

### Near-term Integration
- `EvaluateAudienceFitUseCase` should be called from shortlist/pre-render selection flow.
- It should not live inside `runner.py` business logic; `runner.py` should orchestrate only.

### Mid-term Integration
- `CollectVideoMetricsUseCase` should run from a scheduled collector or autotrigger sidecar.
- Do not block upload flow on metrics collection.

### Long-term Integration
- `RecommendWeightUpdatesUseCase` should write recommendations only.
- A separate application step can apply approved weights into config/DB.

## Rollout Order
1. Extract `AudienceFitPolicy` and wire it before render.
2. Add DB tables for performance snapshots and outcomes.
3. Implement metrics collector adapter.
4. Implement outcome classifier.
5. Implement bounded weight recommendation generator.
6. Later: extend YouTube auth scope for live retitle if still needed.

## Why This Order
- Step 1 gives immediate quality gains.
- Steps 2-4 create a trustworthy learning dataset.
- Step 5 adds automation only after enough signal exists.
- Retitle remains optional salvage, not the main optimization loop.
