def test_evaluate_audience_fit_flags_low_context_inside_joke_conversation():
    from modules.selection_feedback.use_cases.evaluate_audience_fit import (
        EvaluateAudienceFitInput,
        EvaluateAudienceFitUseCase,
    )

    use_case = EvaluateAudienceFitUseCase()
    result = use_case.execute(
        EvaluateAudienceFitInput(
            source_title="Podcast soal meeting internal",
            candidate_title="Mereka semua ketawa waktu dia ngomong itu di ruangan",
            transcript_excerpt="Mereka semua ketawa waktu dia ngomong itu di ruangan, terus yang tadi langsung diem karena cuma mereka yang ngerti maksudnya.",
            niche="podcast",
        )
    )

    assert result.low_context_risk >= 0.8
    assert result.inside_joke_risk >= 0.75
    assert "inside_joke_context" in result.reasons


def test_evaluate_audience_fit_rewards_clear_awam_payoff_clip():
    from modules.selection_feedback.use_cases.evaluate_audience_fit import (
        EvaluateAudienceFitInput,
        EvaluateAudienceFitUseCase,
    )

    use_case = EvaluateAudienceFitUseCase()
    result = use_case.execute(
        EvaluateAudienceFitInput(
            source_title="Penipuan AI makin berbahaya",
            candidate_title="Penipuan AI lewat telepon bisa nguras rekening kamu",
            transcript_excerpt="Penipuan AI lewat telepon sekarang bisa meniru suara keluarga lalu minta OTP. Kalau korban panik, rekening bisa habis dalam hitungan menit.",
            niche="podcast",
        )
    )

    assert result.broad_audience_score >= 0.7
    assert result.low_context_risk < 0.8
    assert result.inside_joke_risk < 0.75
    assert "clear_public_payoff" in result.reasons
