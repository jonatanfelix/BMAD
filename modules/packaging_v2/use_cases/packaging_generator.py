"""
PackagingGeneratorUseCase — Stage 3 of packaging_v2 pipeline.

Generates N distinct packaging variants (overlay_headline + first_spoken_line + caption)
for a clip, using keyword anchors and proposition from earlier stages.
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
from ..domain.value_objects.keyword_result import KeywordResult
from ..domain.value_objects.packaging_variant import PackagingVariant
from ..adapters.json_validator import JsonSchemaValidator, LLMJsonParseError, LLMJsonValidationError

logger = logging.getLogger(__name__)


@dataclass
class PackagingGeneratorInput:
    transcript: str
    keyword_result: Optional[KeywordResult]  # may be None if keyword stage was skipped
    proposition: str                          # from ShiftResult or fallback empty
    niche: str
    clip_idx: int
    job_id: str


@dataclass
class PackagingGeneratorOutput:
    variants: List[PackagingVariant]
    mode: str
    validation_ok: bool
    error: Optional[str]


_HOOK_TYPES_DESCRIPTION = """VARIANT TYPES to cover (use each at most once, cover at least 6 distinct types):
- question: opens with a provocative question
- stat: leads with a specific number or data point
- contrast: "X vs Y" or "before/after" framing
- claim: bold declarative statement
- revelation: "turns out..." or "most people don't know..."
- urgency: time-sensitive or FOMO framing
- social_proof: uses authority, trend, or consensus
- curiosity_gap: withholds key info to compel watching"""


def _build_prompt(inp: PackagingGeneratorInput, variant_count: int) -> str:
    keyword_anchors_str = (
        json.dumps(list(inp.keyword_result.keyword_anchors), ensure_ascii=False)
        if inp.keyword_result
        else "[]"
    )
    proposition_str = inp.proposition or "(derive from transcript)"

    return f"""You are a viral YouTube Shorts packaging specialist.

INPUT:
- transcript: "{inp.transcript[:3000]}"
- keyword_anchors: {keyword_anchors_str}
- niche: "{inp.niche}"
- first_3s_proposition: "{proposition_str}"

TASK:
Generate exactly {variant_count} distinct packaging variants for this clip.
Each variant is a complete content package.

{_HOOK_TYPES_DESCRIPTION}

RULES per variant:
- variant_id: integer 1 through {variant_count} (no gaps, unique)
- hook_type: one of the types above
- overlay_headline: max 60 characters, can be ALL CAPS, no emojis
- first_spoken_line: max 120 characters, punchy opening the speaker would actually say
- caption: max 150 characters including 3 to 5 hashtags
- keyword_anchors: list containing 1-3 of the input keyword_anchors used in this variant
- why_it_works: ONE sentence explaining why this variant would perform well

Respond ONLY with valid JSON, no markdown.

{{
  "schema_version": "packaging_generator.v1",
  "variants": [
    {{
      "variant_id": 1,
      "hook_type": "<type>",
      "overlay_headline": "<max 60 chars>",
      "first_spoken_line": "<max 120 chars>",
      "caption": "<max 150 chars with hashtags>",
      "keyword_anchors": ["<anchor>"],
      "why_it_works": "<one sentence>"
    }}
  ]
}}"""


class PackagingGeneratorUseCase:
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

    def execute(self, inp: PackagingGeneratorInput) -> PackagingGeneratorOutput:
        mode = "shadow" if self._settings.shadow_mode else "active"
        stage_key = f"PACKAGING_GEN_{inp.clip_idx}"
        variant_count = self._settings.variant_count

        try:
            prompt = _build_prompt(inp, variant_count)
            raw = self._llm.generate(prompt, timeout_sec=self._settings.llm_timeout_sec)
            data = self._validator.parse_and_validate(raw, "packaging_generator.v1")

            variants = [PackagingVariant.from_dict(v) for v in data["variants"]]

            artifact = {
                "schema_version": "packaging_generator.v1",
                "variants": [v.as_dict() for v in variants],
                "mode": mode,
                "validation_ok": True,
                "clip_idx": inp.clip_idx,
                "variant_count": len(variants),
            }
            self._artifacts.save(inp.job_id, f"packaging_{inp.clip_idx}", artifact)

            if not self._settings.shadow_mode:
                self._state.mark_done(stage_key, {
                    "variant_count": len(variants),
                    "mode": mode,
                    "validation_ok": True,
                })

            logger.info(
                f"[generator] clip {inp.clip_idx}: "
                f"{len(variants)} variants generated, mode={mode}"
            )
            return PackagingGeneratorOutput(
                variants=variants, mode=mode, validation_ok=True, error=None
            )

        except (LLMError, LLMJsonParseError, LLMJsonValidationError, ValueError) as exc:
            error_str = str(exc)
            logger.warning(f"[generator] clip {inp.clip_idx} failed: {error_str}")
            try:
                self._artifacts.save(inp.job_id, f"packaging_{inp.clip_idx}", {
                    "mode": mode, "validation_ok": False,
                    "error": error_str, "clip_idx": inp.clip_idx,
                })
            except Exception:
                pass
            if not self._settings.shadow_mode:
                self._state.mark_failed(stage_key, error_str)
            return PackagingGeneratorOutput(
                variants=[], mode=mode, validation_ok=False, error=error_str
            )
