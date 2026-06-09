"""
PackagingGraderUseCase — Stage 4 of packaging_v2 pipeline.

Scores all packaging variants on 7 dimensions, selects the winner,
and provides fix suggestions for the top 3.

This is the final stage of packaging_v2. The winner is returned and
can be used to:
  - Set hook_text_hint before subtitle generation (if apply_to_subtitle_hint=True)
  - Override upload metadata title/description/tags (if apply_to_upload_metadata=True)
"""

from __future__ import annotations
import json
import logging
from dataclasses import dataclass
from typing import List, Optional

from ..domain.ports.llm_port import LLMPort, LLMError
from ..domain.ports.artifact_port import ArtifactPort
from ..domain.ports.state_port import StatePort
from ..domain.value_objects.settings import PackagingV2Settings
from ..domain.value_objects.packaging_variant import PackagingVariant
from ..domain.value_objects.packaging_winner import PackagingWinner, SCORE_DIMENSIONS
from ..adapters.json_validator import JsonSchemaValidator, LLMJsonParseError, LLMJsonValidationError

logger = logging.getLogger(__name__)


@dataclass
class PackagingGraderInput:
    variants: List[PackagingVariant]
    transcript: str
    niche: str
    clip_idx: int
    job_id: str


@dataclass
class PackagingGraderOutput:
    winner: Optional[PackagingWinner]
    mode: str
    validation_ok: bool
    error: Optional[str]


def _build_prompt(inp: PackagingGraderInput) -> str:
    variants_json = json.dumps(
        [v.as_dict() for v in inp.variants],
        ensure_ascii=False, indent=2
    )
    dims_list = "\n".join(
        f"{i+1}. {d}: {_DIM_DESCRIPTIONS[d]}"
        for i, d in enumerate(SCORE_DIMENSIONS)
    )
    return f"""You are a YouTube Shorts performance analyst. Grade these packaging variants.

INPUT:
- niche: "{inp.niche}"
- transcript: "{inp.transcript[:2000]}"
- variants:
{variants_json}

TASK:
Score each variant on 7 dimensions (1.0 to 10.0 each), rank them best-to-worst,
select the winner, and suggest the single most impactful fix for the top 3 variants.

SCORING DIMENSIONS:
{dims_list}

total_score = simple average of the 7 dimension scores (2 decimal places).
ranked: sorted by total_score descending (rank 1 = best).
winner = the variant with rank 1.
fix_suggestion_top3: one fix each for the variants ranked 1, 2, 3.

Respond ONLY with valid JSON, no markdown.

{{
  "schema_version": "packaging_grader.v1",
  "ranked": [
    {{
      "variant_id": <int>,
      "rank": <int starting at 1>,
      "scores": {{
        "hook_strength": <1.0-10.0>,
        "specificity": <1.0-10.0>,
        "curiosity_gap": <1.0-10.0>,
        "scroll_stop_power": <1.0-10.0>,
        "keyword_alignment": <1.0-10.0>,
        "caption_cta": <1.0-10.0>,
        "spoken_line_match": <1.0-10.0>
      }},
      "total_score": <float>,
      "audit_reason": "<one sentence why this rank>"
    }}
  ],
  "winner": {{
    "variant_id": <int matching ranked[0].variant_id>,
    "overlay_headline": "<string>",
    "first_spoken_line": "<string>",
    "caption": "<string>"
  }},
  "fix_suggestion_top3": [
    {{
      "variant_id": <int>,
      "weakest_dimension": "<one of the 7 dimension names>",
      "current_score": <float>,
      "fix": "<one actionable sentence>"
    }}
  ]
}}"""


_DIM_DESCRIPTIONS = {
    "hook_strength":      "Does the overlay headline stop the scroll immediately?",
    "specificity":        "Are concrete details (numbers, names, places) present?",
    "curiosity_gap":      "Does it withhold enough to compel watching?",
    "scroll_stop_power":  "Combined visual + text impact (estimate from text alone)",
    "keyword_alignment":  "How well do keywords match what viewers search?",
    "caption_cta":        "Does the caption drive comment/share/save behavior?",
    "spoken_line_match":  "Does first_spoken_line deliver on the overlay promise?",
}


class PackagingGraderUseCase:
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

    def execute(self, inp: PackagingGraderInput) -> PackagingGraderOutput:
        mode = "shadow" if self._settings.shadow_mode else "active"
        stage_key = f"PACKAGING_GRADER_{inp.clip_idx}"

        if not inp.variants:
            return PackagingGraderOutput(
                winner=None, mode=mode, validation_ok=False,
                error="No variants to grade"
            )

        try:
            prompt = _build_prompt(inp)
            raw = self._llm.generate(prompt, timeout_sec=self._settings.llm_timeout_sec)
            data = self._validator.parse_and_validate(raw, "packaging_grader.v1")
            winner = PackagingWinner.from_grader_dict(data)

            artifact = {
                **winner.as_dict(),
                "mode": mode,
                "validation_ok": True,
                "clip_idx": inp.clip_idx,
                "total_variants_graded": len(inp.variants),
                "full_ranked": data.get("ranked", []),
            }
            self._artifacts.save(inp.job_id, f"packaging_{inp.clip_idx}_grader", artifact)

            if not self._settings.shadow_mode:
                self._state.mark_done(stage_key, {
                    "winner_variant_id": winner.variant_id,
                    "winner_score": winner.total_score,
                    "overlay_headline": winner.overlay_headline,
                    "mode": mode,
                    "validation_ok": True,
                })

            logger.info(
                f"[grader] clip {inp.clip_idx}: winner=variant#{winner.variant_id} "
                f"score={winner.total_score:.2f} mode={mode}"
            )
            return PackagingGraderOutput(
                winner=winner, mode=mode, validation_ok=True, error=None
            )

        except (LLMError, LLMJsonParseError, LLMJsonValidationError, ValueError) as exc:
            error_str = str(exc)
            logger.warning(f"[grader] clip {inp.clip_idx} failed: {error_str}")
            try:
                self._artifacts.save(inp.job_id, f"packaging_{inp.clip_idx}_grader", {
                    "mode": mode, "validation_ok": False,
                    "error": error_str, "clip_idx": inp.clip_idx,
                })
            except Exception:
                pass
            if not self._settings.shadow_mode:
                self._state.mark_failed(stage_key, error_str)
            return PackagingGraderOutput(
                winner=None, mode=mode, validation_ok=False, error=error_str
            )
