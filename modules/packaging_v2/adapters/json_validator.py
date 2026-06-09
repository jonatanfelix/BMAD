"""
JsonSchemaValidator — the ONE canonical JSON parser for packaging_v2.

Consolidates the 3 independent implementations scattered across:
- gemini_reranker.py  (regex [.*] approach)
- candidate_scorer.py (sanitize_llm_json)
- hook_validator.py   (_extract_json_object)

All packaging_v2 stages use this single class. Never copy-paste.
"""

from __future__ import annotations
import json
import re
import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema definitions (additionalProperties = not enforced at runtime in this
# lightweight version — full enforcement is via field presence checks).
# Each entry lists: required fields, optional fields, type hints.
# ---------------------------------------------------------------------------

_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "start_optimizer.v1": {
        "required": [
            "schema_version", "chosen", "adjusted_start_time", "delta_sec",
            "first_0_7s_text", "first_3s_proposition", "confidence",
            "reasons", "red_flags_if_any",
        ],
        "types": {
            "chosen": bool,
            "adjusted_start_time": (int, float),
            "delta_sec": (int, float),
            "confidence": (int, float),
            "reasons": list,
            "red_flags_if_any": list,
        },
        "range_checks": {
            "delta_sec": (0.0, 10.0),
            "confidence": (0.0, 1.0),
        },
    },
    "keyword_anchor.v1": {
        "required": [
            "schema_version", "keyword_anchors", "keyword_support", "angle_tags",
        ],
        "types": {
            "keyword_anchors": list,
            "keyword_support": dict,
            "angle_tags": list,
        },
    },
    "packaging_generator.v1": {
        "required": ["schema_version", "variants"],
        "types": {
            "variants": list,
        },
        # Per-variant required fields checked separately
        "variant_required": [
            "variant_id", "hook_type", "overlay_headline",
            "first_spoken_line", "caption", "keyword_anchors", "why_it_works",
        ],
    },
    "packaging_grader.v1": {
        "required": ["schema_version", "ranked", "winner", "fix_suggestion_top3"],
        "types": {
            "ranked": list,
            "winner": dict,
            "fix_suggestion_top3": list,
        },
        "winner_required": [
            "variant_id", "overlay_headline", "first_spoken_line", "caption",
        ],
    },
}

_SCORE_DIMENSIONS = (
    "hook_strength", "specificity", "curiosity_gap", "scroll_stop_power",
    "keyword_alignment", "caption_cta", "spoken_line_match",
)


class LLMJsonParseError(Exception):
    """Raised when the LLM output cannot be parsed as JSON."""


class LLMJsonValidationError(Exception):
    """Raised when parsed JSON fails schema validation."""


class JsonSchemaValidator:
    """
    Step 1: Strip markdown fences (```json ... ```)
    Step 2: Find outermost { } or [ ]
    Step 3: Fix trailing commas before ] or }
    Step 4: json.loads
    Step 5: Validate required fields + types against SCHEMAS
    """

    # -----------------------------------------------------------------------
    # Public API
    # -----------------------------------------------------------------------

    def parse_and_validate(self, raw: str, schema: str) -> dict:
        """
        Parse raw LLM response and validate against the named schema.

        Returns:
            Parsed dict ready for Value Object construction.

        Raises:
            LLMJsonParseError: if JSON cannot be extracted/parsed.
            LLMJsonValidationError: if parsed JSON fails schema checks.
        """
        data = self._parse(raw)
        self._validate(data, schema)
        return data

    def parse_only(self, raw: str) -> Any:
        """Parse without schema validation. For debugging/logging."""
        return self._parse(raw)

    # -----------------------------------------------------------------------
    # Parsing
    # -----------------------------------------------------------------------

    def _parse(self, raw: str) -> Any:
        clean = self._strip_markdown(raw)
        clean = self._extract_json_object(clean)
        clean = self._fix_trailing_commas(clean)
        try:
            return json.loads(clean)
        except json.JSONDecodeError as e:
            raise LLMJsonParseError(
                f"JSON decode failed after cleanup: {e}\nCleaned text: {clean[:500]}"
            ) from e

    @staticmethod
    def _strip_markdown(text: str) -> str:
        """Remove ``` fences, ```json fences, and surrounding whitespace."""
        # Strip ```json ... ``` or ``` ... ```
        text = re.sub(r'```(?:json)?\s*', '', text)
        text = re.sub(r'```\s*', '', text)
        return text.strip()

    @staticmethod
    def _extract_json_object(text: str) -> str:
        """
        Find the outermost { } or [ ] block.
        Handles LLMs that prepend/append explanation text.
        """
        # Try object first, then array
        for open_ch, close_ch in [('{', '}'), ('[', ']')]:
            start = text.find(open_ch)
            end   = text.rfind(close_ch)
            if start != -1 and end != -1 and end > start:
                return text[start:end + 1]
        raise LLMJsonParseError(
            f"No JSON object or array found in LLM output. "
            f"First 300 chars: {text[:300]!r}"
        )

    @staticmethod
    def _fix_trailing_commas(text: str) -> str:
        """
        Remove trailing commas before ] or } — common LLM formatting mistake.
        Example: [1, 2, 3,] -> [1, 2, 3]
        """
        return re.sub(r',\s*([}\]])', r'\1', text)

    # -----------------------------------------------------------------------
    # Validation
    # -----------------------------------------------------------------------

    def _validate(self, data: dict, schema_name: str) -> None:
        schema = _SCHEMAS.get(schema_name)
        if schema is None:
            raise LLMJsonValidationError(f"Unknown schema: '{schema_name}'")

        if not isinstance(data, dict):
            raise LLMJsonValidationError(
                f"Expected dict at top level, got {type(data).__name__}"
            )

        # Required fields
        for field_name in schema.get("required", []):
            if field_name not in data:
                raise LLMJsonValidationError(
                    f"[{schema_name}] Missing required field: '{field_name}'"
                )

        # Type checks
        for field_name, expected_type in schema.get("types", {}).items():
            if field_name in data and not isinstance(data[field_name], expected_type):
                raise LLMJsonValidationError(
                    f"[{schema_name}] Field '{field_name}' expected "
                    f"{expected_type}, got {type(data[field_name]).__name__}"
                )

        # Range checks
        for field_name, (lo, hi) in schema.get("range_checks", {}).items():
            if field_name in data:
                val = float(data[field_name])
                if not (lo <= val <= hi):
                    raise LLMJsonValidationError(
                        f"[{schema_name}] '{field_name}' value {val} "
                        f"out of range [{lo}, {hi}]"
                    )

        # Schema-specific deep checks
        if schema_name == "packaging_generator.v1":
            self._validate_variants(data, schema)
        elif schema_name == "packaging_grader.v1":
            self._validate_grader(data)

    def _validate_variants(self, data: dict, schema: dict) -> None:
        variants = data.get("variants", [])
        if not variants:
            raise LLMJsonValidationError(
                "packaging_generator.v1: 'variants' must be a non-empty list"
            )
        var_required = schema.get("variant_required", [])
        valid_hook_types = {
            "question", "stat", "contrast", "claim",
            "revelation", "urgency", "social_proof", "curiosity_gap",
        }
        seen_ids = set()
        for i, v in enumerate(variants):
            for f in var_required:
                if f not in v:
                    raise LLMJsonValidationError(
                        f"packaging_generator.v1: variant[{i}] missing field '{f}'"
                    )
            if v.get("hook_type") not in valid_hook_types:
                raise LLMJsonValidationError(
                    f"packaging_generator.v1: variant[{i}] invalid hook_type "
                    f"'{v.get('hook_type')}'"
                )
            vid = v.get("variant_id")
            if vid in seen_ids:
                raise LLMJsonValidationError(
                    f"packaging_generator.v1: duplicate variant_id {vid}"
                )
            seen_ids.add(vid)

    def _validate_grader(self, data: dict) -> None:
        ranked = data.get("ranked", [])
        winner = data.get("winner", {})
        fixes  = data.get("fix_suggestion_top3", [])

        if not ranked:
            raise LLMJsonValidationError(
                "packaging_grader.v1: 'ranked' must be a non-empty list"
            )

        # Each ranked entry must have all 7 score dimensions
        for i, entry in enumerate(ranked):
            scores = entry.get("scores", {})
            for dim in _SCORE_DIMENSIONS:
                if dim not in scores:
                    raise LLMJsonValidationError(
                        f"packaging_grader.v1: ranked[{i}] missing score '{dim}'"
                    )
                val = float(scores[dim])
                if not (1.0 <= val <= 10.0):
                    raise LLMJsonValidationError(
                        f"packaging_grader.v1: ranked[{i}].scores.{dim}={val} "
                        f"out of range [1.0, 10.0]"
                    )
            # Verify total_score approximately matches computed mean
            if "total_score" in entry:
                computed = sum(float(scores[d]) for d in _SCORE_DIMENSIONS) / len(_SCORE_DIMENSIONS)
                stated   = float(entry["total_score"])
                if abs(computed - stated) > 0.15:
                    raise LLMJsonValidationError(
                        f"packaging_grader.v1: ranked[{i}].total_score={stated:.3f} "
                        f"doesn't match computed mean {computed:.3f}"
                    )

        # Winner variant_id must match rank-1 entry
        if ranked and winner:
            rank1_id  = ranked[0].get("variant_id")
            winner_id = winner.get("variant_id")
            if rank1_id != winner_id:
                raise LLMJsonValidationError(
                    f"packaging_grader.v1: winner.variant_id={winner_id} "
                    f"doesn't match ranked[0].variant_id={rank1_id}"
                )

        # fix_suggestion_top3: weakest_dimension must be a valid score dimension
        valid_dims = set(_SCORE_DIMENSIONS)
        for i, fix in enumerate(fixes):
            wd = fix.get("weakest_dimension")
            if wd and wd not in valid_dims:
                raise LLMJsonValidationError(
                    f"packaging_grader.v1: fix_suggestion_top3[{i}].weakest_dimension "
                    f"'{wd}' not a valid dimension"
                )
