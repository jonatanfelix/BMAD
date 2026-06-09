from modules.candidate_builder import CandidateBuilder


def _chunks(*texts):
    out = []
    t = 0.0
    for i, tx in enumerate(texts):
        out.append({"chunk_id": i, "start": t, "end": t + 5.0, "text": tx, "topic_id": 1})
        t += 5.0
    return out


def test_candidate_builder_extends_left_for_dangling_start():
    # Anchor at idx=2 ("Rahasia" keyword)
    chunks = _chunks(
        "Ini konteks awal yang ngenalin topik.",
        "Itu masalahnya: banyak orang salah paham.",
        "Rahasia utamanya adalah konsisten.",
        "Makanya lakukan ini setiap hari.",
    )

    b = CandidateBuilder(config={"candidate_builder": {"setup_count": 1, "payoff_count": 1, "max_left_extend": 3}})
    candidates = b.build_candidates(chunks)
    assert candidates, "Expected at least one candidate"

    c = candidates[0]
    # Because start chunk begins with "Itu", it should extend left to include chunk 0.
    assert c["chunk_ids"][0] == 0


def test_candidate_builder_extends_right_for_incomplete_end():
    chunks = _chunks(
        "Hari ini kita bahas cara mulai investasi.",
        "Rahasia utamanya adalah jangan FOMO.",
        "Dan yang paling sering orang salah itu karena",  # incomplete end (connector)
        "mereka ikut-ikutan tanpa paham risiko.",
    )

    b = CandidateBuilder(config={"candidate_builder": {"setup_count": 1, "payoff_count": 0, "max_right_extend": 3}})
    candidates = b.build_candidates(chunks)
    assert candidates
    c = candidates[0]

    # It should extend right to include closure chunk.
    assert c["chunk_ids"][-1] == 3


def test_candidate_builder_extends_right_for_yaitu_and_comma_endings():
    chunks = _chunks(
        "Kita bahas aturan ini.",
        "Rahasia utamanya simpel.",
        "Intinya itu ada satu poin yaitu",  # ends with "yaitu" -> extend
        "kamu harus konsisten setiap hari.",
        "Terus contoh lain, misalnya",  # ends with comma/connector -> extend
        "jangan ikut-ikutan tanpa paham.",
    )

    b = CandidateBuilder(config={"candidate_builder": {"setup_count": 1, "payoff_count": 1, "max_right_extend": 5}})
    candidates = b.build_candidates(chunks)
    assert candidates
    c = candidates[0]
    # Should not end at chunk 2 ("yaitu")
    assert c["chunk_ids"][-1] >= 3
