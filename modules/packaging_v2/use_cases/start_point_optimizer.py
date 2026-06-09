"""
StartPointOptimizerUseCase — Stage 1 of packaging_v2 pipeline.

Determines whether a clip's start time should be shifted forward (up to max_shift_sec)
to eliminate preamble/filler and open with a stronger proposition.

Insertion point in runner.py: BEFORE generate_multi_clips()
"""

from __future__ import annotations
import logging
from dataclasses import dataclass, asdict
from typing import List, Optional

from ..domain.ports.llm_port import LLMPort, LLMError
from ..domain.ports.artifact_port import ArtifactPort
from ..domain.ports.state_port import StatePort
from ..domain.value_objects.settings import PackagingV2Settings
from ..domain.value_objects.candidate import Candidate
from ..domain.value_objects.shift_result import ShiftResult
from ..adapters.json_validator import JsonSchemaValidator, LLMJsonParseError, LLMJsonValidationError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# I/O dataclasses
# ---------------------------------------------------------------------------

@dataclass
class StartPointInput:
    candidate: Candidate
    allowed_cuts: List[float]   # valid timestamps to snap to
    moment_idx: int             # index in ranked_moments list
    job_id: str


@dataclass
class StartPointOutput:
    result: Optional[ShiftResult]
    applied: bool               # True if start was actually mutated
    mode: str                   # "shadow" | "active"
    validation_ok: bool
    error: Optional[str]


# ---------------------------------------------------------------------------
# Prompt builder
# ---------------------------------------------------------------------------

def _build_prompt(candidate: Candidate, allowed_cuts: List[float], max_shift_sec: float) -> str:
    # Show only cuts within reach (original_start + max_shift_sec)
    reachable = sorted(
        c for c in allowed_cuts
        if candidate.start <= c <= candidate.start + max_shift_sec + 0.1
    )
    cuts_str = ", ".join(f"{c:.2f}" for c in reachable) if reachable else str(candidate.start)

    return f"""You are a YouTube Shorts clip editor. Your job is to find the optimal start time for a clip.

INPUT:
- current_start_sec: {candidate.start:.3f}
- allowed_cut_points: [{cuts_str}]
- transcript_window: "{candidate.first_10s_text}"
- clip_duration_sec: {candidate.duration:.1f}

TASK:
Determine if the clip start should shift forward (max +{max_shift_sec:.1f} seconds) to eliminate filler,
preamble, or dangling references. Only shift if the new start opens with a clear proposition
or hook within the first 3 seconds.

RULES:
- chosen=false means keep current_start_sec unchanged
- adjusted_start_time MUST be one of the allowed_cut_points values (or current_start_sec if chosen=false)
- delta_sec = adjusted_start_time - current_start_sec (exactly 0.0 if chosen=false)
- first_0_7s_text: text of approximately first 0.7 seconds after the new start
- first_3s_proposition: the core claim or hook in the first 3 seconds
- confidence: 0.0-1.0 how confident you are in this recommendation
- reasons: list of strings explaining WHY to shift
- red_flags_if_any: list any reason NOT to shift (empty list [] if none)

Respond ONLY with valid JSON, no markdown, no explanation outside the JSON object.

{{
  "schema_version": "start_optimizer.v1",
  "chosen": true or false,
  "adjusted_start_time": <float>,
  "delta_sec": <float>,
  "first_0_7s_text": "<string>",
  "first_3s_proposition": "<string>",
  "confidence": <float 0.0-1.0>,
  "reasons": ["<string>"],
  "red_flags_if_any": ["<string>"]
}}"""


def _snap_to_nearest_cut(adjusted: float, allowed_cuts: List[float], tolerance: float = 0.1) -> float:
    """
    Snap adjusted_start_time to the nearest allowed cut within tolerance.
    Returns the snapped value, or adjusted unchanged if no cut within tolerance.
    """
    if not allowed_cuts:
        return adjusted
    nearest = min(allowed_cuts, key=lambda c: abs(c - adjusted))
    if abs(nearest - adjusted) <= tolerance:
        return nearest
    return adjusted


# ---------------------------------------------------------------------------
# Use Case
# ---------------------------------------------------------------------------

class StartPointOptimizerUseCase:
    """
    Orchestrates the start-point optimization for one clip moment.

    In shadow mode: always computes, saves artifact, does NOT apply shift.
    In active mode: computes, saves artifact, returns adjusted start for apply.
    """

    def __init__(
        self,
        llm: LLMPort,
        validator: JsonSchemaValidator,
        artifacts: ArtifactPort,
        state: StatePort,
        settings: PackagingV2Settings,
    ):
        self._llm       = llm
        self._validator = validator
        self._artifacts = artifacts
        self._state     = state
        self._settings  = settings

    def execute(self, inp: StartPointInput) -> StartPointOutput:
        mode = "shadow" if self._settings.shadow_mode else "active"
        stage_key = f"START_POINT_OPT_{inp.moment_idx}"

        try:
            # 1. Build prompt
            prompt = _build_prompt(
                inp.candidate,
                inp.allowed_cuts,
                self._settings.max_shift_sec,
            )

            # 2. Call LLM
            raw = self._llm.generate(prompt, timeout_sec=self._settings.llm_timeout_sec)

            # 3. Parse + validate
            data = self._validator.parse_and_validate(raw, "start_optimizer.v1")

            # 4. Construct Value Object (validates delta_sec range, confidence, etc.)
            result = ShiftResult.from_dict(data)

            # 5. Additional guard: delta must not exceed max_shift_sec
            if result.delta_sec > self._settings.max_shift_sec:
                logger.warning(
                    f"[start_opt] moment {inp.moment_idx}: LLM delta {result.delta_sec:.2f}s "
                    f"exceeds max {self._settings.max_shift_sec:.2f}s — clamping to no-shift"
                )
                result = ShiftResult.no_shift(inp.candidate.start)

            # 6. Snap to allowed cuts
            if result.chosen and inp.allowed_cuts:
                snapped = _snap_to_nearest_cut(result.adjusted_start_time, inp.allowed_cuts)
                if snapped != result.adjusted_start_time:
                    logger.debug(
                        f"[start_opt] Snapped {result.adjusted_start_time:.3f}s "
                        f"→ {snapped:.3f}s"
                    )
                    # Rebuild with snapped value
                    result = ShiftResult(
                        chosen=result.chosen,
                        adjusted_start_time=snapped,
                        delta_sec=round(snapped - inp.candidate.start, 4),
                        first_0_7s_text=result.first_0_7s_text,
                        first_3s_proposition=result.first_3s_proposition,
                        confidence=result.confidence,
                        reasons=result.reasons,
                        red_flags=result.red_flags,
                        schema_version=result.schema_version,
                    )

            # 7. Save artifact (always, even in shadow)
            artifact = {
                **asdict(result),
                "mode": mode,
                "validation_ok": True,
                "moment_idx": inp.moment_idx,
                "original_start": inp.candidate.start,
            }
            self._artifacts.save(inp.job_id, f"start_point_optimizer_{inp.moment_idx}", artifact)

            # 8. Update state only in active mode
            if not self._settings.shadow_mode:
                self._state.mark_done(stage_key, artifact)

            applied = (
                not self._settings.shadow_mode
                and self._settings.start_optimizer_apply
                and result.chosen
                and result.delta_sec > 0.0
            )

            logger.info(
                f"[start_opt] moment {inp.moment_idx}: "
                f"chosen={result.chosen}, delta={result.delta_sec:.2f}s, "
                f"mode={mode}, applied={applied}"
            )
            return StartPointOutput(
                result=result,
                applied=applied,
                mode=mode,
                validation_ok=True,
                error=None,
            )

        except (LLMError, LLMJsonParseError, LLMJsonValidationError, ValueError) as exc:
            error_str = str(exc)
            logger.warning(
                f"[start_opt] moment {inp.moment_idx} failed "
                f"(fail_open={self._settings.fail_open}): {error_str}"
            )
            # Save failure artifact
            try:
                self._artifacts.save(inp.job_id, f"start_point_optimizer_{inp.moment_idx}", {
                    "mode": mode, "validation_ok": False,
                    "error": error_str, "moment_idx": inp.moment_idx,
                })
            except Exception:
                pass
            if not self._settings.shadow_mode:
                self._state.mark_failed(stage_key, error_str)

            return StartPointOutput(
                result=None, applied=False, mode=mode,
                validation_ok=False, error=error_str,
            )
