"""
test_packaging_grader_rerank.py

Unit tests for PackagingGraderUseCase (Stage 4) and PackagingWinner value object.
Tests the grader's scoring, winner selection, total_score validation,
and fail-open behavior.
"""

import pytest
import sys
import os
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from modules.packaging_v2.use_cases.packaging_grader import (
    PackagingGraderUseCase,
    PackagingGraderInput,
)
from modules.packaging_v2.domain.value_objects.packaging_variant import PackagingVariant
from modules.packaging_v2.domain.value_objects.packaging_winner import (
    PackagingWinner,
    SCORE_DIMENSIONS,
)
from modules.packaging_v2.domain.value_objects.settings import PackagingV2Settings
from modules.packaging_v2.adapters.json_validator import JsonSchemaValidator
from modules.packaging_v2.domain.ports.llm_port import LLMError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_settings(**overrides) -> PackagingV2Settings:
    defaults = dict(
        enabled=True,
        shadow_mode=True,
        strict_json_required=True,
        fail_open=True,
        start_optimizer_enabled=False,
        start_optimizer_apply=False,
        max_shift_sec=4.0,
        keyword_extractor_enabled=False,
        generator_enabled=False,
        variant_count=8,
        grader_enabled=True,
        grader_apply_winner=False,
        apply_to_subtitle_hint=False,
        apply_to_upload_metadata=False,
        llm_provider="gemini_cli",
        llm_model="gemini-2.5-flash",
        llm_timeout_sec=30,
        llm_max_retries=1,
        canary_percent=0,
    )
    defaults.update(overrides)
    return PackagingV2Settings(**defaults)


def _make_variant(variant_id: int, hook_type: str = "question") -> PackagingVariant:
    return PackagingVariant(
        variant_id=variant_id,
        hook_type=hook_type,
        overlay_headline=f"HEADLINE {variant_id}",
        first_spoken_line=f"First spoken line for variant {variant_id}.",
        caption=f"Caption text for variant {variant_id} #tag1 #tag2",
        keyword_anchors=("keyword_one",),
        why_it_works=f"Works because of reason {variant_id}.",
    )


def _all_scores(value: float = 8.0) -> dict:
    return {dim: value for dim in SCORE_DIMENSIONS}


def _grader_response(winner_id: int, scores: dict = None, include_fix: bool = True) -> str:
    """Build a minimal valid grader JSON response."""
    if scores is None:
        scores = _all_scores(8.0)
    total = sum(scores[d] for d in SCORE_DIMENSIONS) / len(SCORE_DIMENSIONS)
    scores_json = ", ".join(f'"{d}": {scores[d]}' for d in SCORE_DIMENSIONS)
    fix_part = ""
    if include_fix:
        fix_part = f"""[
            {{
                "variant_id": {winner_id},
                "weakest_dimension": "caption_cta",
                "current_score": {scores["caption_cta"]},
                "fix": "Improve the caption call-to-action."
            }}
        ]"""
    else:
        fix_part = "[]"

    return f"""{{
        "schema_version": "packaging_grader.v1",
        "ranked": [
            {{
                "variant_id": {winner_id},
                "rank": 1,
                "scores": {{{scores_json}}},
                "total_score": {total:.2f},
                "audit_reason": "Best overall balance of scores."
            }}
        ],
        "winner": {{
            "variant_id": {winner_id},
            "overlay_headline": "WINNER HEADLINE",
            "first_spoken_line": "Winner's first spoken line here.",
            "caption": "Winner caption text #tag1 #tag2"
        }},
        "fix_suggestion_top3": {fix_part}
    }}"""


def _make_use_case(settings=None, llm_response="", llm_raises=None):
    if settings is None:
        settings = _make_settings()

    mock_llm = MagicMock()
    if llm_raises:
        mock_llm.generate.side_effect = llm_raises
    else:
        mock_llm.generate.return_value = llm_response

    mock_artifacts = MagicMock()
    mock_state = MagicMock()
    validator = JsonSchemaValidator()

    uc = PackagingGraderUseCase(
        llm=mock_llm,
        validator=validator,
        artifacts=mock_artifacts,
        state=mock_state,
        settings=settings,
    )
    return uc, mock_llm, mock_artifacts, mock_state


# ---------------------------------------------------------------------------
# Tests: Basic grading
# ---------------------------------------------------------------------------

class TestPackagingGraderBasic:
    def test_valid_grader_response_returns_winner(self):
        response = _grader_response(winner_id=1)
        uc, _, mock_artifacts, mock_state = _make_use_case(
            _make_settings(shadow_mode=True),
            response
        )
        variants = [_make_variant(1)]
        inp = PackagingGraderInput(
            variants=variants, transcript="Some transcript text.",
            niche="tech", clip_idx=1, job_id="job_001"
        )
        out = uc.execute(inp)

        assert out.validation_ok is True
        assert out.winner is not None
        assert out.winner.variant_id == 1
        assert out.winner.total_score == pytest.approx(8.0, abs=0.01)
        assert out.mode == "shadow"
        # Artifact saved
        mock_artifacts.save.assert_called_once()
        # State NOT updated in shadow mode
        mock_state.mark_done.assert_not_called()

    def test_active_mode_updates_state(self):
        response = _grader_response(winner_id=1)
        uc, _, _, mock_state = _make_use_case(
            _make_settings(shadow_mode=False, grader_apply_winner=True),
            response
        )
        variants = [_make_variant(1)]
        inp = PackagingGraderInput(
            variants=variants, transcript="Transcript.",
            niche="finance", clip_idx=2, job_id="job_002"
        )
        out = uc.execute(inp)

        assert out.validation_ok is True
        assert out.mode == "active"
        mock_state.mark_done.assert_called_once()
        # Verify the stage key
        call_args = mock_state.mark_done.call_args
        assert "PACKAGING_GRADER_2" in call_args[0][0]

    def test_no_variants_returns_error_output(self):
        uc, _, _, _ = _make_use_case(_make_settings(), "")
        inp = PackagingGraderInput(
            variants=[], transcript="text",
            niche="auto", clip_idx=0, job_id="job_003"
        )
        out = uc.execute(inp)

        assert out.validation_ok is False
        assert out.winner is None
        assert "No variants" in (out.error or "")


# ---------------------------------------------------------------------------
# Tests: Reranking (winner selection from ranked list)
# ---------------------------------------------------------------------------

class TestReranking:
    def _make_multi_variant_response(self, variant_count: int, winner_id: int) -> str:
        """Build a grader response with multiple ranked variants."""
        all_scores = []
        for i in range(1, variant_count + 1):
            # Give winner_id slightly higher scores (9.0 vs 7.0)
            score_val = 9.0 if i == winner_id else 7.0
            total = score_val
            s = {dim: score_val for dim in SCORE_DIMENSIONS}
            s_json = ", ".join(f'"{d}": {s[d]}' for d in SCORE_DIMENSIONS)
            all_scores.append((i, s_json, total))

        # Sort by total descending, rank accordingly
        all_scores.sort(key=lambda x: x[2], reverse=True)
        ranked_entries = []
        for rank_pos, (vid, s_json, total) in enumerate(all_scores, 1):
            ranked_entries.append(
                f'{{"variant_id": {vid}, "rank": {rank_pos}, '
                f'"scores": {{{s_json}}}, '
                f'"total_score": {total:.2f}, '
                f'"audit_reason": "Rank {rank_pos}."}}'
            )
        ranked_json = ",\n".join(ranked_entries)

        # Top-ranked variant is winner
        actual_winner_id = all_scores[0][0]
        return f"""{{
            "schema_version": "packaging_grader.v1",
            "ranked": [{ranked_json}],
            "winner": {{
                "variant_id": {actual_winner_id},
                "overlay_headline": "WINNER",
                "first_spoken_line": "Winner line.",
                "caption": "Caption #tag"
            }},
            "fix_suggestion_top3": [
                {{"variant_id": {all_scores[0][0]}, "weakest_dimension": "caption_cta",
                  "current_score": 9.0, "fix": "Improve CTA."}},
                {{"variant_id": {all_scores[min(1, len(all_scores)-1)][0]},
                  "weakest_dimension": "specificity", "current_score": 7.0, "fix": "Add numbers."}}
            ]
        }}"""

    def test_winner_is_highest_scored(self):
        response = self._make_multi_variant_response(variant_count=3, winner_id=2)
        uc, _, _, _ = _make_use_case(_make_settings(), response)
        variants = [_make_variant(i, ["question", "stat", "claim"][i-1]) for i in range(1, 4)]
        inp = PackagingGraderInput(
            variants=variants, transcript="text", niche="auto",
            clip_idx=1, job_id="job_004"
        )
        out = uc.execute(inp)

        assert out.validation_ok is True
        assert out.winner is not None
        # Winner should be variant 2 (the one with 9.0 scores)
        assert out.winner.variant_id == 2
        assert out.winner.total_score == pytest.approx(9.0, abs=0.01)

    def test_winner_ranked_ids_order(self):
        response = self._make_multi_variant_response(variant_count=2, winner_id=1)
        uc, _, _, _ = _make_use_case(_make_settings(), response)
        variants = [_make_variant(1), _make_variant(2, "stat")]
        inp = PackagingGraderInput(
            variants=variants, transcript="text", niche="auto",
            clip_idx=1, job_id="job_005"
        )
        out = uc.execute(inp)

        # ranked_ids[0] should be the winner
        assert out.winner.ranked_ids[0] == out.winner.variant_id


# ---------------------------------------------------------------------------
# Tests: PackagingWinner value object
# ---------------------------------------------------------------------------

class TestPackagingWinnerValueObject:
    def _make_winner_dict(self, score: float = 8.0, winner_id: int = 1):
        scores = {dim: score for dim in SCORE_DIMENSIONS}
        total = score
        return {
            "ranked": [{
                "variant_id": winner_id,
                "rank": 1,
                "scores": scores,
                "total_score": total,
                "audit_reason": "Best.",
            }],
            "winner": {
                "variant_id": winner_id,
                "overlay_headline": "HEADLINE",
                "first_spoken_line": "Spoken line here.",
                "caption": "Caption text #tag",
            },
            "fix_suggestion_top3": [{
                "variant_id": winner_id,
                "weakest_dimension": "caption_cta",
                "current_score": score,
                "fix": "Improve the CTA.",
            }],
        }

    def test_from_grader_dict_valid(self):
        d = self._make_winner_dict(score=7.5, winner_id=3)
        winner = PackagingWinner.from_grader_dict(d)
        assert winner.variant_id == 3
        assert winner.total_score == pytest.approx(7.5, abs=0.01)
        assert winner.overlay_headline == "HEADLINE"
        assert len(winner.scores) == 7
        for dim in SCORE_DIMENSIONS:
            assert winner.scores[dim] == pytest.approx(7.5, abs=0.01)

    def test_total_score_out_of_range_raises(self):
        with pytest.raises(ValueError, match="out of range"):
            PackagingWinner(
                variant_id=1,
                overlay_headline="X",
                first_spoken_line="Y",
                caption="Z",
                total_score=0.5,  # below 1.0
                scores={dim: 1.0 for dim in SCORE_DIMENSIONS},
                audit_reason="reason",
                ranked_ids=(1,),
                fix_suggestion_top3=(),
            )

    def test_missing_score_dimension_raises(self):
        incomplete_scores = {dim: 8.0 for dim in list(SCORE_DIMENSIONS)[:-1]}  # one missing
        with pytest.raises(ValueError, match="Missing score dimension"):
            PackagingWinner(
                variant_id=1,
                overlay_headline="X",
                first_spoken_line="Y",
                caption="Z",
                total_score=8.0,
                scores=incomplete_scores,
                audit_reason="reason",
                ranked_ids=(1,),
                fix_suggestion_top3=(),
            )

    def test_total_score_mismatch_raises(self):
        scores = {dim: 8.0 for dim in SCORE_DIMENSIONS}
        with pytest.raises(ValueError, match="doesn't match computed mean"):
            PackagingWinner(
                variant_id=1,
                overlay_headline="X",
                first_spoken_line="Y",
                caption="Z",
                total_score=5.0,  # doesn't match mean of 8.0
                scores=scores,
                audit_reason="reason",
                ranked_ids=(1,),
                fix_suggestion_top3=(),
            )

    def test_as_dict_roundtrip(self):
        d = self._make_winner_dict(score=9.0, winner_id=2)
        winner = PackagingWinner.from_grader_dict(d)
        result = winner.as_dict()
        assert result["variant_id"] == 2
        assert result["total_score"] == pytest.approx(9.0, abs=0.01)
        assert "scores" in result
        assert len(result["scores"]) == 7
        assert "schema_version" in result

    def test_fix_suggestion_preserved(self):
        d = self._make_winner_dict(score=6.0, winner_id=1)
        winner = PackagingWinner.from_grader_dict(d)
        assert len(winner.fix_suggestion_top3) == 1
        fix = winner.fix_suggestion_top3[0]
        assert fix["weakest_dimension"] == "caption_cta"


# ---------------------------------------------------------------------------
# Tests: Fail-open behavior
# ---------------------------------------------------------------------------

class TestGraderFailOpen:
    def test_llm_error_fail_open(self):
        settings = _make_settings(shadow_mode=True, fail_open=True)
        uc, _, mock_artifacts, _ = _make_use_case(
            settings, llm_raises=LLMError("LLM unavailable")
        )
        variants = [_make_variant(1)]
        inp = PackagingGraderInput(
            variants=variants, transcript="text",
            niche="auto", clip_idx=1, job_id="job_failopen"
        )
        out = uc.execute(inp)

        assert out.validation_ok is False
        assert out.winner is None
        assert "LLM unavailable" in (out.error or "")
        mock_artifacts.save.assert_called_once()

    def test_invalid_json_fail_open(self):
        settings = _make_settings(shadow_mode=True, fail_open=True)
        uc, _, _, _ = _make_use_case(settings, "This is not JSON.")

        variants = [_make_variant(1)]
        inp = PackagingGraderInput(
            variants=variants, transcript="text",
            niche="auto", clip_idx=1, job_id="job_failopen2"
        )
        out = uc.execute(inp)

        assert out.validation_ok is False
        assert out.winner is None

    def test_winner_id_mismatch_fail_open(self):
        """If LLM returns winner.variant_id != ranked[0].variant_id, validator rejects."""
        settings = _make_settings(shadow_mode=True, fail_open=True)
        bad_response = """{
            "schema_version": "packaging_grader.v1",
            "ranked": [{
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
            }],
            "winner": {
                "variant_id": 99,
                "overlay_headline": "X",
                "first_spoken_line": "Y",
                "caption": "Z"
            },
            "fix_suggestion_top3": []
        }"""
        uc, _, _, _ = _make_use_case(settings, bad_response)

        variants = [_make_variant(1)]
        inp = PackagingGraderInput(
            variants=variants, transcript="text",
            niche="auto", clip_idx=1, job_id="job_failopen3"
        )
        out = uc.execute(inp)

        assert out.validation_ok is False
        assert out.winner is None
