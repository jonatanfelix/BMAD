"""
test_packaging_v2_contracts.py

Unit tests for JsonSchemaValidator — the canonical JSON parser used by all
packaging_v2 stages. Tests valid/invalid JSON for all 4 schemas.
"""

import pytest
import sys
import os

# Make sure the BMAD modules directory is on the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from modules.packaging_v2.adapters.json_validator import (
    JsonSchemaValidator,
    LLMJsonParseError,
    LLMJsonValidationError,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def validator():
    return JsonSchemaValidator()


# Minimal valid LLM responses for each schema
VALID_START_OPTIMIZER = """{
  "schema_version": "start_optimizer.v1",
  "chosen": true,
  "adjusted_start_time": 12.4,
  "delta_sec": 2.1,
  "first_0_7s_text": "Kenapa harga mobil listrik turun drastis?",
  "first_3s_proposition": "Harga mobil listrik turun drastis",
  "confidence": 0.87,
  "reasons": ["Kalimat pertama adalah pertanyaan retoris langsung ke inti topik"],
  "red_flags_if_any": []
}"""

VALID_KEYWORD_ANCHOR = """{
  "schema_version": "keyword_anchor.v1",
  "keyword_anchors": ["harga mobil listrik", "subsidi EV", "BYD Atto 3"],
  "keyword_support": {
    "harga mobil listrik": "disebutkan 4x, menjadi inti argumen pembicara",
    "subsidi EV": "konteks kebijakan yang mendorong penurunan harga",
    "BYD Atto 3": "brand spesifik yang dijadikan contoh konkret"
  },
  "angle_tags": ["price_war", "ev_market"]
}"""

VALID_PACKAGING_GENERATOR = """{
  "schema_version": "packaging_generator.v1",
  "variants": [
    {
      "variant_id": 1,
      "hook_type": "question",
      "overlay_headline": "KENAPA HARGA MOBIL LISTRIK ANJLOK?",
      "first_spoken_line": "Harga mobil listrik turun 40% dalam 6 bulan—ini yang terjadi.",
      "caption": "Perang harga EV makin sengit! #MobilListrik #EVIndonesia #BYD",
      "keyword_anchors": ["harga mobil listrik"],
      "why_it_works": "Angka spesifik menciptakan rasa urgensi."
    }
  ]
}"""

# Build a valid grader response with matching total_score
_SCORES = {
    "hook_strength": 8.0,
    "specificity": 8.0,
    "curiosity_gap": 8.0,
    "scroll_stop_power": 8.0,
    "keyword_alignment": 8.0,
    "caption_cta": 8.0,
    "spoken_line_match": 8.0,
}
_TOTAL = 8.0  # 56/7

VALID_PACKAGING_GRADER = f"""{{
  "schema_version": "packaging_grader.v1",
  "ranked": [
    {{
      "variant_id": 1,
      "rank": 1,
      "scores": {{
        "hook_strength": 8.0,
        "specificity": 8.0,
        "curiosity_gap": 8.0,
        "scroll_stop_power": 8.0,
        "keyword_alignment": 8.0,
        "caption_cta": 8.0,
        "spoken_line_match": 8.0
      }},
      "total_score": 8.0,
      "audit_reason": "Best overall balance."
    }}
  ],
  "winner": {{
    "variant_id": 1,
    "overlay_headline": "ANJLOK 40%",
    "first_spoken_line": "Harga turun drastis—ini yang terjadi.",
    "caption": "Perang harga EV #MobilListrik"
  }},
  "fix_suggestion_top3": [
    {{
      "variant_id": 1,
      "weakest_dimension": "caption_cta",
      "current_score": 8.0,
      "fix": "Tambahkan ajakan komen di akhir caption."
    }}
  ]
}}"""


# ---------------------------------------------------------------------------
# Parsing tests (step 1-4: strip → extract → fix commas → json.loads)
# ---------------------------------------------------------------------------

class TestParsing:
    def test_parse_clean_json(self, validator):
        result = validator.parse_only('{"key": "value"}')
        assert result == {"key": "value"}

    def test_strip_markdown_fences(self, validator):
        raw = "```json\n{\"key\": 1}\n```"
        result = validator.parse_only(raw)
        assert result["key"] == 1

    def test_strip_plain_fences(self, validator):
        raw = "```\n{\"key\": 2}\n```"
        result = validator.parse_only(raw)
        assert result["key"] == 2

    def test_extract_json_with_preamble(self, validator):
        raw = "Sure, here is the JSON:\n{\"a\": 1}\nLet me know if you need changes."
        result = validator.parse_only(raw)
        assert result["a"] == 1

    def test_fix_trailing_commas(self, validator):
        raw = '{"a": 1, "b": [1, 2, 3,],}'
        result = validator.parse_only(raw)
        assert result["b"] == [1, 2, 3]

    def test_raise_parse_error_on_invalid_json(self, validator):
        with pytest.raises(LLMJsonParseError):
            validator.parse_only("this is not json at all")

    def test_raise_parse_error_no_braces(self, validator):
        with pytest.raises(LLMJsonParseError):
            validator.parse_only("Hello, I am an LLM and I forgot to include JSON.")


# ---------------------------------------------------------------------------
# Schema: start_optimizer.v1
# ---------------------------------------------------------------------------

class TestStartOptimizerSchema:
    SCHEMA = "start_optimizer.v1"

    def test_valid_response(self, validator):
        data = validator.parse_and_validate(VALID_START_OPTIMIZER, self.SCHEMA)
        assert data["chosen"] is True
        assert data["delta_sec"] == pytest.approx(2.1)
        assert data["confidence"] == pytest.approx(0.87)
        assert isinstance(data["reasons"], list)
        assert isinstance(data["red_flags_if_any"], list)

    def test_chosen_false_valid(self, validator):
        raw = """{
            "schema_version": "start_optimizer.v1",
            "chosen": false,
            "adjusted_start_time": 10.3,
            "delta_sec": 0.0,
            "first_0_7s_text": "Some text",
            "first_3s_proposition": "Some prop",
            "confidence": 0.5,
            "reasons": [],
            "red_flags_if_any": ["filler present but not removable"]
        }"""
        data = validator.parse_and_validate(raw, self.SCHEMA)
        assert data["chosen"] is False
        assert data["delta_sec"] == 0.0

    def test_missing_required_field(self, validator):
        raw = """{
            "schema_version": "start_optimizer.v1",
            "chosen": true,
            "adjusted_start_time": 12.0,
            "delta_sec": 2.0,
            "first_0_7s_text": "text",
            "first_3s_proposition": "prop",
            "confidence": 0.8
        }"""
        # Missing: reasons, red_flags_if_any
        with pytest.raises(LLMJsonValidationError, match="Missing required field"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_delta_sec_out_of_range(self, validator):
        raw = """{
            "schema_version": "start_optimizer.v1",
            "chosen": true,
            "adjusted_start_time": 25.0,
            "delta_sec": 15.0,
            "first_0_7s_text": "text",
            "first_3s_proposition": "prop",
            "confidence": 0.8,
            "reasons": ["shifted"],
            "red_flags_if_any": []
        }"""
        with pytest.raises(LLMJsonValidationError, match="out of range"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_confidence_out_of_range(self, validator):
        raw = """{
            "schema_version": "start_optimizer.v1",
            "chosen": false,
            "adjusted_start_time": 10.0,
            "delta_sec": 0.0,
            "first_0_7s_text": "text",
            "first_3s_proposition": "prop",
            "confidence": 1.5,
            "reasons": [],
            "red_flags_if_any": []
        }"""
        with pytest.raises(LLMJsonValidationError, match="out of range"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_wrong_type_for_chosen(self, validator):
        raw = """{
            "schema_version": "start_optimizer.v1",
            "chosen": "yes",
            "adjusted_start_time": 10.0,
            "delta_sec": 0.0,
            "first_0_7s_text": "text",
            "first_3s_proposition": "prop",
            "confidence": 0.5,
            "reasons": [],
            "red_flags_if_any": []
        }"""
        with pytest.raises(LLMJsonValidationError, match="expected"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_wrapped_in_markdown(self, validator):
        raw = "```json\n" + VALID_START_OPTIMIZER + "\n```"
        data = validator.parse_and_validate(raw, self.SCHEMA)
        assert data["chosen"] is True


# ---------------------------------------------------------------------------
# Schema: keyword_anchor.v1
# ---------------------------------------------------------------------------

class TestKeywordAnchorSchema:
    SCHEMA = "keyword_anchor.v1"

    def test_valid_response(self, validator):
        data = validator.parse_and_validate(VALID_KEYWORD_ANCHOR, self.SCHEMA)
        assert len(data["keyword_anchors"]) == 3
        assert "harga mobil listrik" in data["keyword_support"]
        assert len(data["angle_tags"]) == 2

    def test_missing_keyword_anchors(self, validator):
        raw = """{
            "schema_version": "keyword_anchor.v1",
            "keyword_support": {},
            "angle_tags": ["tag_one"]
        }"""
        with pytest.raises(LLMJsonValidationError, match="Missing required field"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_keyword_support_wrong_type(self, validator):
        raw = """{
            "schema_version": "keyword_anchor.v1",
            "keyword_anchors": ["word"],
            "keyword_support": ["this should be a dict"],
            "angle_tags": ["tag_one"]
        }"""
        with pytest.raises(LLMJsonValidationError):
            validator.parse_and_validate(raw, self.SCHEMA)


# ---------------------------------------------------------------------------
# Schema: packaging_generator.v1
# ---------------------------------------------------------------------------

class TestPackagingGeneratorSchema:
    SCHEMA = "packaging_generator.v1"

    def test_valid_response(self, validator):
        data = validator.parse_and_validate(VALID_PACKAGING_GENERATOR, self.SCHEMA)
        assert len(data["variants"]) == 1
        assert data["variants"][0]["hook_type"] == "question"

    def test_missing_variant_field(self, validator):
        raw = """{
            "schema_version": "packaging_generator.v1",
            "variants": [
                {
                    "variant_id": 1,
                    "hook_type": "question",
                    "overlay_headline": "Headline",
                    "first_spoken_line": "Line",
                    "caption": "Caption #tag"
                }
            ]
        }"""
        # Missing: keyword_anchors, why_it_works
        with pytest.raises(LLMJsonValidationError, match="missing field"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_invalid_hook_type(self, validator):
        raw = """{
            "schema_version": "packaging_generator.v1",
            "variants": [
                {
                    "variant_id": 1,
                    "hook_type": "meme",
                    "overlay_headline": "Headline",
                    "first_spoken_line": "Line",
                    "caption": "Caption",
                    "keyword_anchors": [],
                    "why_it_works": "reason"
                }
            ]
        }"""
        with pytest.raises(LLMJsonValidationError, match="invalid hook_type"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_duplicate_variant_id(self, validator):
        raw = """{
            "schema_version": "packaging_generator.v1",
            "variants": [
                {
                    "variant_id": 1,
                    "hook_type": "question",
                    "overlay_headline": "A",
                    "first_spoken_line": "B",
                    "caption": "C",
                    "keyword_anchors": [],
                    "why_it_works": "reason"
                },
                {
                    "variant_id": 1,
                    "hook_type": "stat",
                    "overlay_headline": "D",
                    "first_spoken_line": "E",
                    "caption": "F",
                    "keyword_anchors": [],
                    "why_it_works": "reason2"
                }
            ]
        }"""
        with pytest.raises(LLMJsonValidationError, match="duplicate variant_id"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_empty_variants_list(self, validator):
        raw = '{"schema_version": "packaging_generator.v1", "variants": []}'
        with pytest.raises(LLMJsonValidationError, match="non-empty"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_all_valid_hook_types(self, validator):
        hook_types = [
            "question", "stat", "contrast", "claim",
            "revelation", "urgency", "social_proof", "curiosity_gap",
        ]
        for ht in hook_types:
            raw = f"""{{
                "schema_version": "packaging_generator.v1",
                "variants": [{{
                    "variant_id": 1,
                    "hook_type": "{ht}",
                    "overlay_headline": "Headline",
                    "first_spoken_line": "Line",
                    "caption": "Caption",
                    "keyword_anchors": [],
                    "why_it_works": "reason"
                }}]
            }}"""
            data = validator.parse_and_validate(raw, self.SCHEMA)
            assert data["variants"][0]["hook_type"] == ht


# ---------------------------------------------------------------------------
# Schema: packaging_grader.v1
# ---------------------------------------------------------------------------

class TestPackagingGraderSchema:
    SCHEMA = "packaging_grader.v1"

    def test_valid_response(self, validator):
        data = validator.parse_and_validate(VALID_PACKAGING_GRADER, self.SCHEMA)
        assert len(data["ranked"]) == 1
        assert data["winner"]["variant_id"] == 1
        assert len(data["fix_suggestion_top3"]) == 1

    def test_missing_score_dimension(self, validator):
        # Remove one score dimension
        raw = """{
            "schema_version": "packaging_grader.v1",
            "ranked": [
                {
                    "variant_id": 1,
                    "rank": 1,
                    "scores": {
                        "hook_strength": 8.0,
                        "specificity": 8.0,
                        "curiosity_gap": 8.0,
                        "scroll_stop_power": 8.0,
                        "keyword_alignment": 8.0,
                        "caption_cta": 8.0
                    },
                    "total_score": 8.0,
                    "audit_reason": "Best."
                }
            ],
            "winner": {"variant_id": 1, "overlay_headline": "X", "first_spoken_line": "Y", "caption": "Z"},
            "fix_suggestion_top3": []
        }"""
        # Missing: spoken_line_match
        with pytest.raises(LLMJsonValidationError, match="missing score"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_score_out_of_range(self, validator):
        raw = """{
            "schema_version": "packaging_grader.v1",
            "ranked": [
                {
                    "variant_id": 1,
                    "rank": 1,
                    "scores": {
                        "hook_strength": 11.0,
                        "specificity": 8.0,
                        "curiosity_gap": 8.0,
                        "scroll_stop_power": 8.0,
                        "keyword_alignment": 8.0,
                        "caption_cta": 8.0,
                        "spoken_line_match": 8.0
                    },
                    "total_score": 8.43,
                    "audit_reason": "Best."
                }
            ],
            "winner": {"variant_id": 1, "overlay_headline": "X", "first_spoken_line": "Y", "caption": "Z"},
            "fix_suggestion_top3": []
        }"""
        with pytest.raises(LLMJsonValidationError, match="out of range"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_total_score_mismatch(self, validator):
        raw = """{
            "schema_version": "packaging_grader.v1",
            "ranked": [
                {
                    "variant_id": 1,
                    "rank": 1,
                    "scores": {
                        "hook_strength": 8.0,
                        "specificity": 8.0,
                        "curiosity_gap": 8.0,
                        "scroll_stop_power": 8.0,
                        "keyword_alignment": 8.0,
                        "caption_cta": 8.0,
                        "spoken_line_match": 8.0
                    },
                    "total_score": 5.0,
                    "audit_reason": "Best."
                }
            ],
            "winner": {"variant_id": 1, "overlay_headline": "X", "first_spoken_line": "Y", "caption": "Z"},
            "fix_suggestion_top3": []
        }"""
        with pytest.raises(LLMJsonValidationError, match="total_score"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_winner_variant_id_mismatch(self, validator):
        raw = """{
            "schema_version": "packaging_grader.v1",
            "ranked": [
                {
                    "variant_id": 1,
                    "rank": 1,
                    "scores": {
                        "hook_strength": 8.0,
                        "specificity": 8.0,
                        "curiosity_gap": 8.0,
                        "scroll_stop_power": 8.0,
                        "keyword_alignment": 8.0,
                        "caption_cta": 8.0,
                        "spoken_line_match": 8.0
                    },
                    "total_score": 8.0,
                    "audit_reason": "Best."
                }
            ],
            "winner": {"variant_id": 99, "overlay_headline": "X", "first_spoken_line": "Y", "caption": "Z"},
            "fix_suggestion_top3": []
        }"""
        with pytest.raises(LLMJsonValidationError, match="winner.variant_id"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_invalid_weakest_dimension(self, validator):
        raw = """{
            "schema_version": "packaging_grader.v1",
            "ranked": [
                {
                    "variant_id": 1,
                    "rank": 1,
                    "scores": {
                        "hook_strength": 8.0,
                        "specificity": 8.0,
                        "curiosity_gap": 8.0,
                        "scroll_stop_power": 8.0,
                        "keyword_alignment": 8.0,
                        "caption_cta": 8.0,
                        "spoken_line_match": 8.0
                    },
                    "total_score": 8.0,
                    "audit_reason": "Best."
                }
            ],
            "winner": {"variant_id": 1, "overlay_headline": "X", "first_spoken_line": "Y", "caption": "Z"},
            "fix_suggestion_top3": [
                {"variant_id": 1, "weakest_dimension": "not_a_real_dimension", "current_score": 5.0, "fix": "Fix it"}
            ]
        }"""
        with pytest.raises(LLMJsonValidationError, match="not a valid dimension"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_empty_ranked_list(self, validator):
        raw = """{
            "schema_version": "packaging_grader.v1",
            "ranked": [],
            "winner": {"variant_id": 1, "overlay_headline": "X", "first_spoken_line": "Y", "caption": "Z"},
            "fix_suggestion_top3": []
        }"""
        with pytest.raises(LLMJsonValidationError, match="non-empty"):
            validator.parse_and_validate(raw, self.SCHEMA)

    def test_unknown_schema_name(self, validator):
        with pytest.raises(LLMJsonValidationError, match="Unknown schema"):
            validator.parse_and_validate('{"key": "val"}', "nonexistent.v1")
