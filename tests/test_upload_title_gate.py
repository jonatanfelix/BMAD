from modules.upload_title_gate import evaluate_title_for_upload


def test_title_gate_blocks_context_dependent_fragment():
    ok, reasons, metrics = evaluate_title_for_upload(
        "Misalnya kita pernah KPR dan sebagainya"
    )

    assert ok is False
    assert any(r.startswith("TITLE_CONTEXT_PREFIX") for r in reasons)
    assert metrics["weakness_score"] >= 2


def test_title_gate_allows_specific_value_title():
    ok, reasons, metrics = evaluate_title_for_upload(
        "Efek Halving Bitcoin Bukan Instan? Ini Penjelasannya"
    )

    assert ok is True
    assert reasons == []
    assert metrics["weakness_score"] == 0
