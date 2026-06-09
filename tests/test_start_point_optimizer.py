"""
test_start_point_optimizer.py

Unit tests for StartPointOptimizerUseCase (Stage 1 of packaging_v2).
All external dependencies (LLM, ArtifactPort, StatePort) are mocked.
"""

import pytest
import sys
import os
from unittest.mock import MagicMock, call

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from modules.packaging_v2.use_cases.start_point_optimizer import (
    StartPointOptimizerUseCase,
    StartPointInput,
)
from modules.packaging_v2.domain.value_objects.candidate import Candidate
from modules.packaging_v2.domain.value_objects.settings import PackagingV2Settings
from modules.packaging_v2.domain.value_objects.shift_result import ShiftResult
from modules.packaging_v2.adapters.json_validator import JsonSchemaValidator
from modules.packaging_v2.domain.ports.llm_port import LLMError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_settings(**overrides) -> PackagingV2Settings:
    """Build a PackagingV2Settings with sensible test defaults."""
    defaults = dict(
        enabled=True,
        shadow_mode=True,
        strict_json_required=True,
        fail_open=True,
        start_optimizer_enabled=True,
        start_optimizer_apply=False,
        max_shift_sec=4.0,
        keyword_extractor_enabled=False,
        generator_enabled=False,
        variant_count=8,
        grader_enabled=False,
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


def _make_candidate(start=10.0, end=70.0, text="This is the clip transcript text."):
    return Candidate(
        start=start,
        end=end,
        text=text,
        duration=end - start,
        chunk_ids=("chunk_1", "chunk_2"),
    )


def _make_llm_response(
    chosen=True,
    adjusted_start_time=12.1,
    delta_sec=2.1,
    confidence=0.87,
):
    return f"""{{
  "schema_version": "start_optimizer.v1",
  "chosen": {"true" if chosen else "false"},
  "adjusted_start_time": {adjusted_start_time},
  "delta_sec": {delta_sec},
  "first_0_7s_text": "First words after shift.",
  "first_3s_proposition": "Strong opening hook here.",
  "confidence": {confidence},
  "reasons": ["Opens with a strong hook"],
  "red_flags_if_any": []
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

    uc = StartPointOptimizerUseCase(
        llm=mock_llm,
        validator=validator,
        artifacts=mock_artifacts,
        state=mock_state,
        settings=settings,
    )
    return uc, mock_llm, mock_artifacts, mock_state


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestStartPointOptimizerShadowMode:
    """In shadow mode: compute + artifact saved, but state NOT updated, applied=False."""

    def test_chosen_true_shadow_mode_not_applied(self):
        settings = _make_settings(shadow_mode=True, start_optimizer_apply=True)
        response = _make_llm_response(chosen=True, adjusted_start_time=12.1, delta_sec=2.1)
        uc, mock_llm, mock_artifacts, mock_state = _make_use_case(settings, response)

        inp = StartPointInput(
            candidate=_make_candidate(start=10.0),
            allowed_cuts=[10.0, 12.1, 14.0],
            moment_idx=0,
            job_id="test_job_001",
        )
        out = uc.execute(inp)

        assert out.validation_ok is True
        assert out.result is not None
        assert out.result.chosen is True
        assert out.mode == "shadow"
        assert out.applied is False  # shadow → never applied
        # Artifact saved even in shadow
        mock_artifacts.save.assert_called_once()
        # State NOT updated in shadow
        mock_state.mark_done.assert_not_called()

    def test_chosen_false_shadow(self):
        settings = _make_settings(shadow_mode=True)
        response = _make_llm_response(chosen=False, adjusted_start_time=10.0, delta_sec=0.0)
        uc, _, mock_artifacts, mock_state = _make_use_case(settings, response)

        inp = StartPointInput(
            candidate=_make_candidate(start=10.0),
            allowed_cuts=[10.0, 12.0],
            moment_idx=1,
            job_id="test_job_002",
        )
        out = uc.execute(inp)

        assert out.validation_ok is True
        assert out.result.chosen is False
        assert out.result.delta_sec == 0.0
        assert out.applied is False
        mock_artifacts.save.assert_called_once()
        mock_state.mark_done.assert_not_called()


class TestStartPointOptimizerActiveMode:
    """In active mode with apply=True: applied=True when chosen and delta>0."""

    def test_active_apply_true_shifts_start(self):
        settings = _make_settings(shadow_mode=False, start_optimizer_apply=True)
        response = _make_llm_response(chosen=True, adjusted_start_time=12.0, delta_sec=2.0)
        uc, _, mock_artifacts, mock_state = _make_use_case(settings, response)

        inp = StartPointInput(
            candidate=_make_candidate(start=10.0),
            allowed_cuts=[10.0, 12.0, 14.0],
            moment_idx=0,
            job_id="test_job_003",
        )
        out = uc.execute(inp)

        assert out.validation_ok is True
        assert out.result.chosen is True
        assert out.applied is True
        assert out.mode == "active"
        mock_artifacts.save.assert_called_once()
        mock_state.mark_done.assert_called_once()

    def test_active_apply_false_does_not_apply(self):
        settings = _make_settings(shadow_mode=False, start_optimizer_apply=False)
        response = _make_llm_response(chosen=True, adjusted_start_time=12.0, delta_sec=2.0)
        uc, _, _, _ = _make_use_case(settings, response)

        inp = StartPointInput(
            candidate=_make_candidate(start=10.0),
            allowed_cuts=[10.0, 12.0],
            moment_idx=0,
            job_id="test_job_004",
        )
        out = uc.execute(inp)

        assert out.applied is False  # apply=False prevents mutation

    def test_active_chosen_false_not_applied(self):
        settings = _make_settings(shadow_mode=False, start_optimizer_apply=True)
        response = _make_llm_response(chosen=False, adjusted_start_time=10.0, delta_sec=0.0)
        uc, _, _, _ = _make_use_case(settings, response)

        inp = StartPointInput(
            candidate=_make_candidate(start=10.0),
            allowed_cuts=[10.0, 12.0],
            moment_idx=0,
            job_id="test_job_005",
        )
        out = uc.execute(inp)

        assert out.applied is False  # chosen=False → never applied


class TestSnapToAllowedCuts:
    """Verifies that the use case snaps adjusted_start_time to allowed_cuts."""

    def test_snaps_to_nearest_cut(self):
        settings = _make_settings(shadow_mode=False, start_optimizer_apply=True)
        # LLM says 12.05 but allowed cut is exactly 12.0
        response = _make_llm_response(chosen=True, adjusted_start_time=12.05, delta_sec=2.05)
        uc, _, _, _ = _make_use_case(settings, response)

        inp = StartPointInput(
            candidate=_make_candidate(start=10.0),
            allowed_cuts=[10.0, 12.0, 14.0],
            moment_idx=0,
            job_id="test_job_006",
        )
        out = uc.execute(inp)

        # Should snap to 12.0 (within 0.1 tolerance)
        assert out.result.adjusted_start_time == pytest.approx(12.0, abs=0.01)

    def test_no_cuts_available_keeps_llm_value(self):
        settings = _make_settings(shadow_mode=False, start_optimizer_apply=True)
        response = _make_llm_response(chosen=True, adjusted_start_time=12.3, delta_sec=2.3)
        uc, _, _, _ = _make_use_case(settings, response)

        inp = StartPointInput(
            candidate=_make_candidate(start=10.0),
            allowed_cuts=[],  # No allowed cuts
            moment_idx=0,
            job_id="test_job_007",
        )
        out = uc.execute(inp)

        # Without cuts, value stays as-is from LLM
        assert out.result.adjusted_start_time == pytest.approx(12.3, abs=0.01)


class TestMaxShiftGuard:
    """Verifies that delta_sec > max_shift_sec causes a fallback to no-shift."""

    def test_delta_exceeding_max_clamps_to_no_shift(self):
        settings = _make_settings(shadow_mode=False, start_optimizer_apply=True, max_shift_sec=4.0)
        # LLM claims delta = 5.0 but validator allows up to 10.0 in schema,
        # the use case clamps it at max_shift_sec=4.0
        # However the validator's range_check allows 0-10. Let's use 4.5 which passes
        # schema but exceeds settings.max_shift_sec=4.0.
        raw = """{
            "schema_version": "start_optimizer.v1",
            "chosen": true,
            "adjusted_start_time": 14.5,
            "delta_sec": 4.5,
            "first_0_7s_text": "text",
            "first_3s_proposition": "prop",
            "confidence": 0.9,
            "reasons": ["big shift"],
            "red_flags_if_any": []
        }"""
        uc, _, _, _ = _make_use_case(settings, raw)

        inp = StartPointInput(
            candidate=_make_candidate(start=10.0),
            allowed_cuts=[10.0, 14.5],
            moment_idx=0,
            job_id="test_job_008",
        )
        out = uc.execute(inp)

        # Use case should clamp: delta > max_shift_sec → no-shift
        assert out.result.chosen is False
        assert out.result.delta_sec == 0.0
        assert out.applied is False


class TestFailOpen:
    """Verifies fail-open behavior: LLM/parse errors return error output, never raise."""

    def test_llm_error_fail_open(self):
        settings = _make_settings(shadow_mode=True, fail_open=True)
        uc, _, mock_artifacts, _ = _make_use_case(
            settings, llm_raises=LLMError("LLM unavailable")
        )

        inp = StartPointInput(
            candidate=_make_candidate(),
            allowed_cuts=[10.0],
            moment_idx=0,
            job_id="test_job_009",
        )
        out = uc.execute(inp)

        assert out.validation_ok is False
        assert out.result is None
        assert out.applied is False
        assert "LLM unavailable" in (out.error or "")
        # Failure artifact still saved
        mock_artifacts.save.assert_called_once()

    def test_json_parse_error_fail_open(self):
        settings = _make_settings(shadow_mode=True, fail_open=True)
        uc, _, mock_artifacts, _ = _make_use_case(
            settings, llm_response="This is not JSON at all."
        )

        inp = StartPointInput(
            candidate=_make_candidate(),
            allowed_cuts=[10.0],
            moment_idx=0,
            job_id="test_job_010",
        )
        out = uc.execute(inp)

        assert out.validation_ok is False
        assert out.result is None
        mock_artifacts.save.assert_called_once()

    def test_validation_error_fail_open(self):
        settings = _make_settings(shadow_mode=True, fail_open=True)
        # Valid JSON but fails schema (missing required fields)
        uc, _, _, _ = _make_use_case(
            settings, llm_response='{"schema_version": "start_optimizer.v1"}'
        )

        inp = StartPointInput(
            candidate=_make_candidate(),
            allowed_cuts=[10.0],
            moment_idx=0,
            job_id="test_job_011",
        )
        out = uc.execute(inp)

        assert out.validation_ok is False
        assert out.result is None


class TestShiftResultValueObject:
    """Unit tests for ShiftResult value object directly."""

    def test_valid_shift(self):
        r = ShiftResult(
            chosen=True,
            adjusted_start_time=12.0,
            delta_sec=2.0,
            first_0_7s_text="text",
            first_3s_proposition="prop",
            confidence=0.9,
            reasons=["good reason"],
            red_flags=[],
        )
        assert r.chosen is True
        assert r.delta_sec == 2.0

    def test_no_shift_factory(self):
        r = ShiftResult.no_shift(10.3)
        assert r.chosen is False
        assert r.delta_sec == 0.0
        assert r.adjusted_start_time == 10.3

    def test_chosen_false_delta_nonzero_raises(self):
        with pytest.raises(ValueError, match="chosen=False but delta_sec"):
            ShiftResult(
                chosen=False,
                adjusted_start_time=12.0,
                delta_sec=2.0,  # invalid: must be 0.0 when chosen=False
                first_0_7s_text="",
                first_3s_proposition="",
                confidence=0.5,
                reasons=[],
                red_flags=[],
            )

    def test_delta_sec_out_of_range_raises(self):
        with pytest.raises(ValueError, match="out of range"):
            ShiftResult(
                chosen=True,
                adjusted_start_time=21.0,
                delta_sec=11.0,
                first_0_7s_text="",
                first_3s_proposition="",
                confidence=0.5,
                reasons=[],
                red_flags=[],
            )

    def test_confidence_out_of_range_raises(self):
        with pytest.raises(ValueError, match="out of range"):
            ShiftResult(
                chosen=True,
                adjusted_start_time=12.0,
                delta_sec=2.0,
                first_0_7s_text="",
                first_3s_proposition="",
                confidence=1.5,
                reasons=[],
                red_flags=[],
            )

    def test_from_dict(self):
        d = {
            "schema_version": "start_optimizer.v1",
            "chosen": True,
            "adjusted_start_time": 12.5,
            "delta_sec": 2.5,
            "first_0_7s_text": "First words",
            "first_3s_proposition": "The core claim",
            "confidence": 0.88,
            "reasons": ["opens strong"],
            "red_flags_if_any": [],
        }
        r = ShiftResult.from_dict(d)
        assert r.chosen is True
        assert r.delta_sec == pytest.approx(2.5)
        assert r.confidence == pytest.approx(0.88)
        assert r.red_flags == []
