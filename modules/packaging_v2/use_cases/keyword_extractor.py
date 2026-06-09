"""
KeywordAnchorExtractorUseCase — Stage 2 of packaging_v2 pipeline.

Extracts searchable keyword anchors from a clip transcript for use in
overlay/caption/SEO metadata.

Insertion point in runner.py: per-clip, AFTER transcript ready, BEFORE subtitle.
"""

from __future__ import annotations
import logging
from dataclasses import dataclass
from typing import Optional

from ..domain.ports.llm_port import LLMPort, LLMError
from ..domain.ports.artifact_port import ArtifactPort
from ..domain.ports.state_port import StatePort
from ..domain.value_objects.settings import PackagingV2Settings
from ..domain.value_objects.keyword_result import KeywordResult
from ..adapters.json_validator import JsonSchemaValidator, LLMJsonParseError, LLMJsonValidationError

logger = logging.getLogger(__name__)


@dataclass
class KeywordInput:
    transcript: str
    niche: str
    duration_sec: float
    clip_idx: int
    job_id: str


@dataclass
class KeywordOutput:
    result: Optional[KeywordResult]
    mode: str
    validation_ok: bool
    error: Optional[str]


def _build_prompt(inp: KeywordInput) -> str:
    return f"""You are an SEO and content strategist for YouTube Shorts.

INPUT:
- transcript: "{inp.transcript[:3000]}"
- niche: "{inp.niche}"
- duration_sec: {inp.duration_sec:.1f}

TASK:
Extract the most important searchable keywords from this transcript.
Focus on: specific names (brands, people, products), numbers, events, and concepts
that a viewer would search for. Avoid generic terms like "video", "content", "watch".

OUTPUT RULES:
- keyword_anchors: 3 to 6 strings, each max 4 words, specific and searchable
- keyword_support: object mapping each anchor to ONE sentence explaining why it is central
- angle_tags: 2 to 4 thematic tags in snake_case (lowercase letters, digits, underscores only)

Respond ONLY with valid JSON, no markdown.

{{
  "schema_version": "keyword_anchor.v1",
  "keyword_anchors": ["<keyword 1>", "<keyword 2>", "..."],
  "keyword_support": {{
    "<keyword 1>": "<one sentence>",
    "<keyword 2>": "<one sentence>"
  }},
  "angle_tags": ["<tag_1>", "<tag_2>"]
}}"""


class KeywordAnchorExtractorUseCase:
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

    def execute(self, inp: KeywordInput) -> KeywordOutput:
        mode = "shadow" if self._settings.shadow_mode else "active"
        stage_key = f"KEYWORD_ANCHOR_{inp.clip_idx}"

        try:
            prompt = _build_prompt(inp)
            raw = self._llm.generate(prompt, timeout_sec=self._settings.llm_timeout_sec)
            data = self._validator.parse_and_validate(raw, "keyword_anchor.v1")
            result = KeywordResult.from_dict(data)

            artifact = {
                "schema_version": result.schema_version,
                "keyword_anchors": list(result.keyword_anchors),
                "keyword_support": dict(result.keyword_support),
                "angle_tags": list(result.angle_tags),
                "mode": mode,
                "validation_ok": True,
                "clip_idx": inp.clip_idx,
            }
            self._artifacts.save(inp.job_id, f"keyword_anchor_{inp.clip_idx}", artifact)

            if not self._settings.shadow_mode:
                self._state.mark_done(stage_key, artifact)

            logger.info(
                f"[keyword] clip {inp.clip_idx}: "
                f"anchors={list(result.keyword_anchors)}, mode={mode}"
            )
            return KeywordOutput(result=result, mode=mode, validation_ok=True, error=None)

        except (LLMError, LLMJsonParseError, LLMJsonValidationError, ValueError) as exc:
            error_str = str(exc)
            logger.warning(f"[keyword] clip {inp.clip_idx} failed: {error_str}")
            try:
                self._artifacts.save(inp.job_id, f"keyword_anchor_{inp.clip_idx}", {
                    "mode": mode, "validation_ok": False,
                    "error": error_str, "clip_idx": inp.clip_idx,
                })
            except Exception:
                pass
            if not self._settings.shadow_mode:
                self._state.mark_failed(stage_key, error_str)
            return KeywordOutput(result=None, mode=mode, validation_ok=False, error=error_str)
