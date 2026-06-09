from unittest.mock import patch


def test_sanitize_llm_json_cases():
    from modules.candidate_scorer import sanitize_llm_json

    assert sanitize_llm_json('```json\n{"hook_score": 7.2, "verdict": "moderate"}\n```') == '{"hook_score": 7.2, "verdict": "moderate"}'
    assert sanitize_llm_json('```\n{"hook_score": 5.0}\n```') == '{"hook_score": 5.0}'
    assert sanitize_llm_json('{"hook_score": 8.0, "verdict": "strong",}') == '{"hook_score": 8.0, "verdict": "strong"}'
    assert sanitize_llm_json('{"hook_score": 6.0, "verdict": "moderate"}') == '{"hook_score": 6.0, "verdict": "moderate"}'


def test_extract_hook_text_cases():
    from modules.candidate_scorer import extract_hook_text

    c1 = {
        "start": 0.0,
        "words": [
            {"word": "Gue", "start": 0.5},
            {"word": "hampir", "start": 1.2},
            {"word": "kehilangan", "start": 1.8},
            {"word": "ini", "start": 9.0},
        ],
    }
    assert extract_hook_text(c1) == "Gue hampir kehilangan"

    c2 = {"start": 0.0, "words": [], "text": "Fallback text here"}
    assert extract_hook_text(c2) == "Fallback text here"

    c3 = {"start": 0.0, "words": [], "text": ""}
    assert extract_hook_text(c3) is None

    c4 = {"start": 2.0, "words": [{"word": "Test", "start": 2.0}]}
    assert extract_hook_text(c4) == "Test"


def test_apply_diversity_filter_all_one_segment():
    from modules.candidate_scorer import apply_diversity_filter

    candidates = [{"start": float(i), "heuristic_score": 1.0 - (i * 0.01)} for i in range(20)]
    out = apply_diversity_filter(candidates, top_k=15, max_per_segment=3)
    assert len(out) == 15
    assert out == candidates[:15]


def test_apply_diversity_filter_even_segments():
    from modules.candidate_scorer import apply_diversity_filter

    starts = [0, 5, 10, 15, 20, 60, 65, 70, 75, 80, 120, 125, 130, 135, 140, 180, 185, 190, 195, 200]
    candidates = [{"start": float(s), "heuristic_score": 100 - i} for i, s in enumerate(starts)]
    out = apply_diversity_filter(candidates, top_k=15, max_per_segment=3)

    assert len(out) == 15
    seg_counts = {}
    for c in out:
        seg = int(c.get("start", 0.0) // 60)
        seg_counts[seg] = seg_counts.get(seg, 0) + 1

    assert seg_counts.get(0, 0) >= 3
    assert seg_counts.get(1, 0) >= 3
    assert seg_counts.get(2, 0) >= 3
    assert seg_counts.get(3, 0) >= 3


def test_score_candidates_skips_llm_when_disabled():
    from modules.candidate_scorer import CandidateScorer

    cfg = {
        "scoring": {
            "weights": {"hook": 0.35, "context": 0.45, "payoff": 0.2, "retention": 0.0},
            "diversity_penalty": 0.0,
            "llm_hook_scorer": {"enabled": False},
        }
    }
    scorer = CandidateScorer(config=cfg)
    c1 = {
        "text": "Ini adalah penjelasan penting tentang strategi yang sering diabaikan banyak orang.",
        "duration": 20.0,
        "topic_id": 1,
    }
    c2 = {
        "text": "Penjelasan ini membahas langkah konkret agar keputusan finansial lebih tepat setiap hari.",
        "duration": 20.0,
        "topic_id": 2,
    }

    out = scorer.score_candidates([c1, c2])
    assert len(out) == 2
    assert all("heuristic_score" in c for c in out)
    assert all("llm_hook_score" not in c for c in out)


def test_score_hook_with_llm_clamps_score_and_parses_clean_json():
    from modules.candidate_scorer import score_hook_with_llm

    candidate = {"start": 0.0, "words": [{"word": "Gue", "start": 0.2}, {"word": "kaget", "start": 0.8}], "text": ""}

    with patch("modules.candidate_scorer.gemini_cli.call", return_value='{"hook_score": 12.7, "verdict": "strong", "signals": ["curiosity_gap"], "reason": "ok", "confidence": "high"}') as mocked:
        out = score_hook_with_llm(candidate, 1, "podcast", None, {"model": "gemini-2.5-flash", "timeout_sec": 10})
        assert out["hook_score"] == 10.0
        assert out["verdict"] == "strong"
        assert out["hook_text"] == "Gue kaget"
        mocked.assert_called_once()


def test_score_hook_with_llm_parses_markdown_wrapped_json():
    from modules.candidate_scorer import score_hook_with_llm

    candidate = {"start": 0.0, "words": [{"word": "Ini", "start": 0.1}], "text": ""}
    raw = '```json\n{"hook_score": 7.2, "verdict": "moderate"}\n```'
    with patch("modules.candidate_scorer.gemini_cli.call", return_value=raw):
        out = score_hook_with_llm(candidate, 2, "podcast", None, {})
        assert out["hook_score"] == 7.2
        assert out["verdict"] == "moderate"


def test_score_hook_with_llm_parses_trailing_comma_json():
    from modules.candidate_scorer import score_hook_with_llm

    candidate = {"start": 0.0, "words": [{"word": "Ini", "start": 0.1}], "text": ""}
    with patch("modules.candidate_scorer.gemini_cli.call", return_value='{"hook_score": 5.0, "verdict": "weak",}'):
        out = score_hook_with_llm(candidate, 3, "podcast", None, {})
        assert out["hook_score"] == 5.0
        assert out["verdict"] == "weak"


def test_score_hook_with_llm_normalizes_signals_to_list_str():
    from modules.candidate_scorer import score_hook_with_llm

    candidate = {"start": 0.0, "words": [{"word": "Ini", "start": 0.1}], "text": ""}
    with patch("modules.candidate_scorer.gemini_cli.call", return_value='{"hook_score": 6.3, "verdict": "moderate", "signals": {"curiosity_gap": 0.9, "noise": 0.0}}'):
        out = score_hook_with_llm(candidate, 31, "podcast", None, {})
        assert out["hook_score"] == 6.3
        assert out["signals"] == ["curiosity_gap"]


def test_score_hook_with_llm_timeout_fallback():
    from modules.candidate_scorer import score_hook_with_llm

    candidate = {"start": 0.0, "words": [{"word": "Ini", "start": 0.1}], "text": ""}
    with patch("modules.candidate_scorer.gemini_cli.call", side_effect=TimeoutError("timeout")):
        out = score_hook_with_llm(candidate, 4, "podcast", None, {})
        assert out["hook_score"] is None
        assert out["verdict"] == "LLM_SCORE_UNAVAILABLE"


def test_score_hook_with_llm_invalid_json_fallback():
    from modules.candidate_scorer import score_hook_with_llm

    candidate = {"start": 0.0, "words": [{"word": "Ini", "start": 0.1}], "text": ""}
    with patch("modules.candidate_scorer.gemini_cli.call", return_value="this-is-not-json"):
        out = score_hook_with_llm(candidate, 5, "podcast", None, {})
        assert out["hook_score"] is None
        assert out["verdict"] == "LLM_SCORE_UNAVAILABLE"


def test_score_hook_with_llm_no_hook_text_skips_call():
    from modules.candidate_scorer import score_hook_with_llm

    candidate = {"start": 0.0, "words": [], "text": ""}
    with patch("modules.candidate_scorer.gemini_cli.call") as mocked:
        out = score_hook_with_llm(candidate, 6, "podcast", None, {})
        assert out["hook_score"] is None
        assert out["verdict"] == "LLM_SCORE_UNAVAILABLE"
        assert out["reason"] == "no_hook_text"
        mocked.assert_not_called()
