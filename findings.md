# Findings & Decisions

## Requirements
- Analyze the user's proposed next priorities for BMAD with deep reasoning.
- Ground the analysis in the current BMAD implementation state, not only conversational memory.
- Judge leverage, dependencies, and risk for each proposed item.
- Recommend the best execution order for the next development loop.

## Research Findings
- Existing planning files in `D:/BMAD` were stale and still centered on an older OpenClaw approval-loop problem.
- Current real state is materially ahead of those files:
  - daily target `5/5` was achieved,
  - upload path works again,
  - SEO regeneration exists,
  - scheduler can bypass normal windows until target is met,
  - watchdog logic was hardened.
- Because of that, the next roadmap should optimize selection quality and feedback learning, not just service recovery.
- Current shortlist/quality system already partially implements broad-audience logic:
  - `D:/BMAD/modules/candidate_scorer.py` already has `payoff`, `social_tension`, and `early_payoff` dimensions.
  - `D:/BMAD/modules/transcript_pre_render_grade.py` already blocks clips that are not standalone, low-payoff, or too technical for awam viewers.
- This means priority `broad-audience evaluator` is not greenfield; the real question is where to inject it more decisively in shortlist selection and how to separate it from hook-only scoring.
- The proposed `low-context/inside-joke blocker` also already exists in partial form under different names:
  - `NOT_STANDALONE`
  - `LOW_CLARITY`
  - clarity/self-contained checks in `upload_quality_gate.py`
- Therefore, the likely gap is not absence of the concept, but weak enforcement timing and incomplete feature coverage for conversational/inside-joke transcripts.
- `D:/BMAD/modules/upload_title_gate.py` already rejects contextless transcript-like titles, so title-level low-context protection exists.
- `D:/BMAD/modules/youtube_uploader.py` already pushes the generator/reviewer toward awam, problem/payoff-first packaging and supports multiple regeneration rounds.
- `D:/BMAD/bmad_mcp/db.py` currently tracks operational upload state (`uploads`, `daily_quota`) but not outcome/performance telemetry such as views, velocity, or winner/loser labels.
- This strongly suggests priority `collector performa video ke DB` is a true missing foundation, while `broad-audience` and `low-context blocker` are more about consolidation and stronger placement in the funnel.
- `D:/BMAD/modules/youtube_uploader.py` only has upload + readonly scopes, so live retitle/update scope is not currently enabled.
- `D:/BMAD/modules/hook_validator.py` already has a retry-with-feedback loop and can consume curated examples from `D:/BMAD/runtime/research/learning_references.json`.
- `D:/BMAD/runtime/research/learning_references.json` is currently manual reference memory, not a measured performance dataset.
- `D:/BMAD/modules/packaging_v2/orchestrator.py` stores clip-level winner summaries, but those summaries are not linked back to actual YouTube outcome metrics.
- No current module inspection shows a real performance collector for uploaded videos (views, view velocity, likes/comments, publish-age-normalized outcomes).
- No current module inspection shows a native live-retitle path (`videos.update`) or the required broader YouTube scope for metadata updates.
- SmartPipeline V2 has only a shallow niche heuristic for `comedy`; there is no dedicated broad-audience/humor evaluator wired as a first-class shortlist signal.
- `D:/BMAD/modules/packaging_v2` is already a strong local example of hexagonal/clean architecture inside BMAD:
  - domain ports (`domain/ports/*.py`)
  - use cases (`use_cases/packaging_grader.py`)
  - adapters (`adapters/*`)
  - orchestrator composition at the boundary
- This means new roadmap work does not need a whole-project rewrite; the safer move is to add a new bounded context for `selection feedback` using the same pattern.

## Emerging Analysis
- Priority `collector performa video ke DB` is the cleanest missing foundation.
- Priority `winner/loser updater` should come only after the collector exists, because current artifacts are not enough to safely learn from outcomes.
- Priority `low-context/inside-joke blocker` is likely the fastest quality win because it addresses a recurring current failure mode and can reuse existing partial signals.
- Priority `broad-audience/humor evaluator` is valuable, but it should probably be framed as a new consolidated shortlist dimension rather than a separate ad hoc scorer bolted on top.
- Priority `re-auth metadata scope for live retitle` is real but lowest leverage right now; it optimizes salvage after publish, not source selection quality before publish.
- Architecturally, the cleanest next step is not to bolt more heuristics into `runner.py`, but to introduce a small bounded context that owns:
  - performance observation,
  - winner/loser labeling,
  - score recommendation updates,
  - and reusable broad-audience/inside-joke evaluation.

## Technical Decisions
| Decision | Rationale |
|----------|-----------|
| Analyze priorities against current BMAD modules | Prevents giving generic strategy that ignores existing gates/scorers and current failure modes. |
| Treat this as roadmap analysis, not implementation yet | The user asked for deep analysis first; code changes should follow a clear order. |
| Give extra weight to low-context filtering and performance collection | Recent failures show content-context mismatch is a recurring blocker, and learning loops need data. |

## Issues Encountered
| Issue | Resolution |
|-------|------------|
| Planning files were stale and misaligned with the active system state | Replaced them with a new plan focused on roadmap analysis. |
| `session-catchup.py` gave no visible report | Fell back to direct review of planning files and known recent system state. |

## Resources
- `D:/BMAD/task_plan.md`
- `D:/BMAD/findings.md`
- `D:/BMAD/progress.md`
- `D:/BMAD/selection_feedback_design.md`
- Upcoming inspection targets: shortlist/scoring, transcript gating, packaging/title generation, DB/performance storage.
- Inspected files:
  - `D:/BMAD/modules/candidate_scorer.py`
  - `D:/BMAD/modules/transcript_pre_render_grade.py`
  - `D:/BMAD/modules/upload_title_gate.py`
  - `D:/BMAD/modules/youtube_uploader.py`
  - `D:/BMAD/bmad_mcp/db.py`
  - `D:/BMAD/modules/smart_pipeline_v2.py`
  - `D:/BMAD/modules/hook_validator.py`
  - `D:/BMAD/modules/packaging_v2/orchestrator.py`
  - `D:/BMAD/runtime/research/learning_references.json`

## Deliverable Snapshot
- Added concrete architecture/design artifact: `D:/BMAD/selection_feedback_design.md`
- The design includes:
  - bounded context split,
  - DB schema for performance snapshots/outcomes/weight recommendations,
  - `AudienceFitPolicy` domain model,
  - ports/adapters structure aligned with `packaging_v2`,
  - rollout order from immediate quality win to learning loop.
- Added implementation artifact(s):
  - `D:/BMAD/modules/selection_feedback/__init__.py`
  - `D:/BMAD/modules/selection_feedback/domain/value_objects/audience_fit_score.py`
  - `D:/BMAD/modules/selection_feedback/use_cases/evaluate_audience_fit.py`
  - `D:/BMAD/tests/test_audience_fit_policy.py`

## Implementation Findings
- First implementation target will be `AudienceFitPolicy` only, not the full feedback loop.
- The thinnest safe integration point is `D:/BMAD/modules/candidate_scorer.py` because it already owns shortlist floors/bonuses.
- Existing candidate scorer tests are lightweight and isolated, so they are a good place to add TDD coverage for the new policy behavior.
- Implemented first bounded-context slice at `D:/BMAD/modules/selection_feedback`.
- Added reusable `AudienceFitScore` value object and `EvaluateAudienceFitUseCase`.
- Current first-pass heuristic outputs:
  - `broad_audience_score`
  - `low_context_risk`
  - `inside_joke_risk`
  - `humor_score`
  - `reasons`
- Wired `D:/BMAD/modules/candidate_scorer.py` to:
  - reject shortlist candidates when low-context / inside-joke risk crosses thresholds,
  - add a conservative broad-audience bonus for clear awam clips,
  - persist audience-fit details into candidate score metadata.
- Scope limit for this slice:
  - wired only to shortlist scoring,
  - not yet reused by `transcript_pre_render_grade.py`, `upload_quality_gate.py`, or the later feedback collector.
- Targeted tests now pass, including scorer regressions.
- Next implementation step is the DB foundation, not the collector itself.
- The schema slice to implement first is already defined in `D:/BMAD/selection_feedback_design.md`:
  - `upload_performance_snapshots`
  - `upload_outcomes`
  - `selection_weight_recommendations`
  - optional `selection_weights`
- The right place for these tables is still `D:/BMAD/bmad_mcp/db.py`, but the future collector/classifier logic should stay in the new bounded context, not move into the DB module.
- DB foundation is now implemented in `D:/BMAD/bmad_mcp/db.py`.
- Added new helper methods:
  - `record_upload_performance_snapshot`
  - `list_upload_performance_snapshots`
  - `record_upload_outcome`
  - `get_upload_outcome`
  - `record_selection_weight_recommendation`
  - `list_selection_weight_recommendations`
  - `upsert_selection_weight`
  - `list_selection_weights`
- Targeted DB tests pass using isolated temp SQLite files, so the live runtime DB was not touched during verification.
- `D:/BMAD/modules/youtube_uploader.py` already has a reusable authenticated YouTube client and readonly scope, so the first metrics collector can piggyback on that surface without new OAuth work.
- The collector slice should normalize metrics in the use case, not the adapter, so domain behavior stays testable without Google client objects.
- Implemented collector slice artifacts:
  - `D:/BMAD/modules/selection_feedback/adapters/youtube_metrics_adapter.py`
  - `D:/BMAD/modules/selection_feedback/use_cases/collect_video_metrics.py`
- The adapter is intentionally thin:
  - fetches `videos().list(part='statistics,snippet')`
  - returns raw `views`, `likes`, `comments`, `published_at`, `fetched_at`
- The use case owns normalization logic:
  - `age_hours`
  - `view_velocity_per_hour`
  - `engagement_rate`
  - persistence through the DB helper layer
- Collector tests now pass in isolation, so the next safe step is an `outcome classifier`, not weight learning yet.
- The first classifier should stay simple and auditable:
  - use latest snapshot,
  - require a minimum age window,
  - classify from `view_velocity_per_hour` + `engagement_rate`,
  - persist `reason` and `confidence` through the DB helper layer.
- Implemented classifier slice artifact:
  - `D:/BMAD/modules/selection_feedback/use_cases/classify_clip_outcome.py`
- Current classifier behavior is intentionally simple and explainable:
  - `insufficient_data` if `age_hours < min_age_hours`
  - `winner` if both velocity and engagement cross winner thresholds
  - `loser` if both velocity and engagement stay below loser thresholds
  - otherwise `neutral`
- Classifier tests pass together with collector + DB regression tests.
- This means the feedback loop now has three working layers:
  - audience-fit shortlist policy,
  - metric collection,
  - outcome labeling.
- The next safe layer is recommendation generation only, not auto-application.
- Because full pre-publish feature history per upload is not yet persisted, the first recommendation use case should consume explicit aggregate inputs rather than pretending the system already has a rich learner dataset.
- Implemented recommendation slice artifact:
  - `D:/BMAD/modules/selection_feedback/use_cases/recommend_weight_updates.py`
- Current recommendation behavior is intentionally conservative:
  - requires minimum sample size,
  - ignores tiny signal deltas,
  - bounds each delta tightly,
  - persists recommendations only,
  - does not auto-apply any weight changes.
- Recommendation tests pass together with the DB feedback layer.
- This means the bounded context now has four working layers:
  - audience-fit shortlist policy,
  - metric collection,
  - outcome labeling,
  - bounded recommendation generation.
- The biggest remaining honesty gap is still missing pre-publish feature history persistence.
- Current recommendation generation can work only from explicit aggregated inputs because BMAD still does not durably store the full feature trace that produced each uploaded clip.
- Implemented feature-history persistence slice:
  - DB table `upload_feature_history`
  - DB helpers `record_upload_feature_history` and `list_upload_feature_history`
  - use case `PersistUploadFeatureHistoryUseCase`
- Current feature-history storage keeps both:
  - normalized first-class columns (`heuristic_score`, `final_score`, `transcript_score`, `hook_score`, `broad_audience_score`, `low_context_risk`, `inside_joke_risk`, `humor_score`)
  - raw JSON payload for extensibility
- Feature-history tests pass together with DB feedback regressions.
- This closes the biggest data honesty gap before future runtime integration.
- Runtime helper wiring is now in place in `D:/BMAD/runner.py` for the main upload path.
- Feature history is now persisted when clips are:
  - queued/deferred,
  - held after metadata rejection,
  - successfully uploaded.
- `record_upload` and `enqueue_upload` now return `upload_id`, which allows feature history to upsert against the same upload row instead of creating disconnected traces.
- `upload_feature_history` now upserts on `upload_id`, so queue -> hold -> upload can keep one evolving feature record per clip.
- The next highest-value step is now sidecar automation, not more schema work.
- `modules.youtube_autotrigger.YouTubeAutotrigger.run_once()` is the cleanest existing periodic hook for feedback automation because it already executes once per cycle and writes structured status.
- Implemented sidecar orchestrator artifact:
  - `D:/BMAD/modules/selection_feedback/orchestrator.py`
- Current sidecar behavior per cycle:
  - list recent uploaded videos,
  - collect metrics if no snapshot exists,
  - classify outcome if no outcome exists,
  - derive bounded recommendation inputs from available outcome + feature-history joins,
  - persist recommendations only.
- `D:/BMAD/modules/youtube_autotrigger.py` now calls the sidecar once per cycle and records the summary in status output.
- Sidecar/autotrigger tests pass together with feedback DB regressions.
- The next small honesty win after sidecar automation was richer pre-publish runtime context, not more recommendation logic.
- `D:/BMAD/runner.py` now emits a richer `feature_payload` for upload feature history, including:
  - source title from the download stage,
  - hook verdict and hook signals,
  - hook and intro stage statuses,
  - `core_duration_sec`, `intro_duration_sec`, and `total_duration_sec`,
  - intro output path.
- Duration math depends on `moment.start` and `moment.end`, so test fixtures need both fields when verifying total duration behavior.
- Targeted verification passes for the enriched payload path:
  - `D:/BMAD/tests/test_runner_feature_history.py`
  - `D:/BMAD/tests/test_upload_feature_history.py`
- This keeps the feature-history row useful for later winner/loser analysis without yet changing any live weights.
- Autotrigger/OpenClaw spam was not only a config problem; source intake could still continue outside schedule windows when there were no pending uploads yet.
- `D:/BMAD/bmad_mcp/tools/orchestration.py` now checks the upload schedule before source discovery and returns `Upload intake paused` when the current window is closed.
- `D:/BMAD/config/app_config.yaml` was also tightened to strict schedule behavior by disabling:
  - `catchup_immediate_if_missed`
  - `allow_first_immediate_if_empty`
  - `allow_immediate_until_target`
- Targeted schedule/autotrigger verification passes:
  - `D:/BMAD/tests/test_daily_quota_pending_pause.py`
  - `D:/BMAD/tests/test_upload_schedule.py`
  - `D:/BMAD/tests/test_youtube_autotrigger.py`
- Live runtime inspection showed autotrigger was already behaving correctly after the hotfix:
  - `D:/BMAD/runtime/youtube/youtube_autotrigger_status.json` reported `Upload intake paused`
  - `D:/BMAD/runtime/logs/youtube_autotrigger.log.out.log` showed repeated `SCHEDULE_WINDOW_CLOSED`, not new source intake
- The remaining spam came from a worker job that had already started before the config/hotfix landed.
- That running job kept using stale in-memory `youtube` config and continued trying uploads even after quota errors set BMAD locks.
- `D:/BMAD/runner.py` now refreshes live runtime controls from `app_config.yaml` at the top of each upload-loop iteration.
- `D:/BMAD/runner.py` now checks BMAD upload blocker locks (`yt_quota_exceeded`, `yt_upload_limit_exceeded`, `yt_auth_error`) before starting the next clip upload attempt and immediately after an upload failure.
- This means a long-running worker can now pick up stricter schedule config mid-run and will stop/defer remaining clips once YouTube quota or upload-limit locks fire instead of continuing to spam retries across later clips.
- A second runtime gap also existed: `runtime/queue.txt` still contained a large backlog of MCP-submitted source URLs, so restarting the worker alone could immediately resume source/OpenClaw processing outside schedule windows.
- `D:/BMAD/runner.py` daemon mode now checks `_get_queue_pause_reason()` before popping the next queue job.
- Queue intake now pauses when either of these are true:
  - BMAD upload blocker locks are active
  - the upload schedule window is currently closed
- This moves the schedule/quota stop earlier, before queued source jobs can trigger another full processing/OpenClaw cycle.
- Targeted verification for this runner-side hotfix passes:
  - `D:/BMAD/tests/test_runner_runtime_controls.py`
  - `D:/BMAD/tests/test_runner_feature_history.py`
  - `D:/BMAD/tests/test_daily_quota_pending_pause.py`
  - `D:/BMAD/tests/test_upload_schedule.py`
  - `D:/BMAD/tests/test_youtube_autotrigger.py`

## Visual/Browser Findings
- No browser/image findings in this session.

---
*Update this file after every 2 view/browser/search operations*
*This prevents visual information from being lost*
