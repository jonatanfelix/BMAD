import json


def _write_transcript(path, words):
    # words: list of (word,start,end)
    seg = {
        "id": 1,
        "start": words[0][1] if words else 0.0,
        "end": words[-1][2] if words else 0.0,
        "text": " ".join([w[0] for w in words]),
        "words": [{"word": w[0], "start": w[1], "end": w[2]} for w in words],
    }
    path.write_text(json.dumps({"segments": [seg]}), encoding="utf-8")


def test_hook_penalizes_greeting(tmp_path):
    from modules.retention_features import compute_retention_score

    text = "Halo guys hari ini kita bahas sesuatu yang penting banget"
    score, reasons, metrics = compute_retention_score(text, 25.0, words_timing=None)
    assert metrics["hook"] < 0.6
    assert "HOOK_FILLER" in reasons


def test_dead_air_ratio_detected_from_word_timing(tmp_path):
    from modules.retention_features import load_transcript_words, compute_retention_score

    p = tmp_path / "transcript_1.json"
    # Create big gaps between words
    words = [
        ("ini", 0.0, 0.2),
        ("dia", 1.8, 2.0),  # gap 1.6s
        ("kuncinya", 3.6, 3.9),  # gap 1.6s
        ("ya", 5.5, 5.6),
    ]
    _write_transcript(p, words)
    wt = load_transcript_words(p)
    score, reasons, metrics = compute_retention_score("ini dia kuncinya ya", 6.0, words_timing=wt)
    assert metrics["dead_air_ratio"] > 0.18
    assert any(r.startswith("DEAD_AIR_HIGH") for r in reasons)
    assert score < 70


def test_duration_fit_prefers_20_to_40_sec():
    from modules.retention_features import duration_fit_score

    assert duration_fit_score(30.0) > duration_fit_score(55.0)
    assert duration_fit_score(30.0) > duration_fit_score(14.0)
