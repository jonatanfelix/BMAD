def test_candidate_scorer_uses_retention_weight_to_penalize_intro_text():
    from modules.candidate_scorer import CandidateScorer

    cfg = {
        "scoring": {
            "weights": {"hook": 0.0, "context": 0.0, "payoff": 0.0, "retention": 1.0},
            "diversity_penalty": 0.0,
        }
    }
    scorer = CandidateScorer(config=cfg)

    c_good = {"text": "Ini dia kuncinya: jangan lakukan ini kalau mau cepat paham", "duration": 30.0, "topic_id": 1}
    c_bad = {"text": "Halo guys jangan lupa subscribe ya, kita mulai sekarang", "duration": 30.0, "topic_id": 2}
    out = scorer.score_candidates([c_bad, c_good])
    assert out[0]["text"] == c_good["text"]
    assert out[0]["scores"]["retention_score"] >= out[1]["scores"]["retention_score"]


def test_candidate_scorer_blocks_low_context_candidates_when_audience_fit_enabled():
    from modules.candidate_scorer import CandidateScorer

    cfg = {
        "scoring": {
            "weights": {"hook": 0.0, "context": 1.0, "payoff": 0.0, "retention": 0.0},
            "diversity_penalty": 0.0,
            "audience_fit": {
                "enabled": True,
                "broad_audience_bonus": 0.12,
                "low_context_block_threshold": 0.8,
                "inside_joke_block_threshold": 0.75,
            },
        }
    }
    scorer = CandidateScorer(config=cfg)

    c_bad = {
        "text": "Mereka semua ketawa waktu dia ngomong itu di ruangan terus yang tadi cuma mereka yang ngerti.",
        "duration": 30.0,
        "topic_id": 1,
    }
    c_good = {
        "text": "Penipuan AI lewat telepon bisa nguras rekening kamu dalam hitungan menit kalau korban panik kasih OTP.",
        "duration": 30.0,
        "topic_id": 2,
    }
    out = scorer.score_candidates([c_bad, c_good])

    assert len(out) == 1
    assert out[0]["text"] == c_good["text"]
    assert out[0]["scores"]["audience_fit_broad_audience"] >= 0.7


def test_candidate_scorer_adds_broad_audience_bonus_to_clear_clip():
    from modules.candidate_scorer import CandidateScorer

    cfg = {
        "scoring": {
            "weights": {"hook": 0.0, "context": 1.0, "payoff": 0.0, "retention": 0.0},
            "diversity_penalty": 0.0,
            "audience_fit": {
                "enabled": True,
                "broad_audience_bonus": 0.15,
                "low_context_block_threshold": 0.8,
                "inside_joke_block_threshold": 0.75,
            },
        }
    }
    scorer = CandidateScorer(config=cfg)

    c_plain = {
        "text": "Pembahasan strategi layanan operasional perusahaan ini berjalan cukup jelas untuk tim yang hadir di ruangan.",
        "duration": 30.0,
        "topic_id": 1,
    }
    c_clear = {
        "text": "Penipuan AI lewat telepon bisa nguras rekening kamu dalam hitungan menit kalau korban panik kasih OTP.",
        "duration": 30.0,
        "topic_id": 2,
    }
    out = scorer.score_candidates([c_plain, c_clear])

    by_text = {item["text"]: item for item in out}
    assert by_text[c_clear["text"]]["score"] > by_text[c_plain["text"]]["score"]
