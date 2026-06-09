# Task Plan: Selection Feedback Sidecar Automation

## Goal
Enrich persisted `selection_feedback` feature history with a slightly richer runtime trace from `runner.py` so later learning/review flows have more useful pre-publish context without changing live selection weights.

## Current Phase
Phase 4

## Phases

### Phase 1: Re-ground Current State
- [x] Re-read current runner feature-history helpers and tests
- [x] Confirm the next safe step is payload enrichment only
- [x] Keep scope limited to additive runtime trace fields
- **Status:** complete

### Phase 2: Test Design (TDD)
- [x] Extend runner feature-history tests for richer payload fields
- [x] Fix fixture shape so duration math is exercised correctly
- [x] Keep tests isolated from live API and live runtime DB
- **Status:** complete

### Phase 3: Runner Payload Enrichment
- [x] Capture source title from download stage
- [x] Capture hook verdict/signals and stage status
- [x] Capture intro status, intro output path, and duration totals
- **Status:** complete

### Phase 4: Verification
- [x] Run targeted feature-history tests
- [x] Confirm `test_runner_feature_history.py` and `test_upload_feature_history.py` pass
- [x] Update planning files with findings/results
- **Status:** complete

### Phase 5: Delivery
- [ ] Decide whether the next loop should expand runtime feature coverage or add recommendation review/apply workflow
- **Status:** in progress

## Key Questions
1. Which additional runtime signals are most valuable to persist next beyond the new source/hook/intro fields?
2. Should recommendation review stay fully manual, or is a gated apply flow worth building next?
3. How much more feature enrichment belongs in `runner.py` before introducing a dedicated mapper/adapter?
4. Which downstream join/query will consume the richer payload first?

## Decisions Made
| Decision | Rationale |
|----------|-----------|
| Enrich `runner.py` payload incrementally instead of adding a new abstraction first | The next missing value is richer data capture, and the existing helper is already the narrow boundary. |
| Keep payload additions additive and optional | Missing stage outputs should not break queue/hold/upload flows. |
| Defer recommendation auto-apply | Runtime automation still stops at persistence for now. |

## Errors Encountered
| Error | Attempt | Resolution |
|-------|---------|------------|
| Enriched runner test initially could not compute clip duration | 1 | Added `start`/`end` to the test fixture so duration logic is exercised correctly. |

## Notes
- Feature history now stores a richer runtime trace for later feedback analysis.
- What remains is broader runtime signal coverage and/or an approval/apply path for recommendations.
