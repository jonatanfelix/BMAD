def test_build_feature_history_payload_extracts_scores_from_state_and_clip():
    import runner

    state = {
        "stages": {
            "DOWNLOAD": {"status": "DONE", "result": {"title": "Source Title Besar"}},
            "PRE_RENDER_QUALITY_2": {"status": "DONE", "result": {"score": 82.0}},
            "HOOK_VALIDATE_2": {"status": "DONE", "result": {"grade": {"overall_score": 8.6}, "signals": ["clarity", "stakes"], "verdict": "strong"}},
            "INTRO_2": {"status": "DONE", "result": {"intro_duration_sec": 1.8, "output_path": "D:/BMAD/runtime/jobs/job_x/output_vertical_2_intro.mp4"}},
        }
    }
    clip = {
        "clip_idx": 2,
        "moment": {
            "start": 12.0,
            "end": 22.0,
            "score": 74.0,
            "candidate_title": "Penipuan AI lewat telepon bisa nguras rekening kamu",
            "niche": "podcast",
            "transcript": "Penipuan AI lewat telepon sekarang bisa meniru suara keluarga.",
            "broad_audience_score": 0.77,
            "low_context_risk": 0.12,
            "inside_joke_risk": 0.08,
            "humor_score": 0.0,
        },
    }

    payload = runner._build_feature_history_payload(state, clip)

    assert payload["heuristic_score"] == 74.0
    assert payload["transcript_score"] == 82.0
    assert payload["hook_score"] == 86.0
    assert payload["broad_audience_score"] == 0.77
    assert payload["feature_payload"]["candidate_title"] == clip["moment"]["candidate_title"]
    assert payload["feature_payload"]["source_title"] == "Source Title Besar"
    assert payload["feature_payload"]["hook_verdict"] == "strong"
    assert payload["feature_payload"]["hook_signals"] == ["clarity", "stakes"]
    assert payload["feature_payload"]["core_duration_sec"] == 10.0
    assert payload["feature_payload"]["intro_duration_sec"] == 1.8
    assert payload["feature_payload"]["total_duration_sec"] == 11.8
    assert payload["feature_payload"]["hook_stage_status"] == "DONE"
    assert payload["feature_payload"]["intro_stage_status"] == "DONE"


def test_persist_feature_history_for_clip_uses_upload_row(monkeypatch):
    import runner

    captured = {}

    class FakeUseCase:
        def __init__(self, feedback_repo):
            self.feedback_repo = feedback_repo

        def execute(self, inp):
            captured.update(inp.__dict__)
            return inp.__dict__

    monkeypatch.setattr(runner, "PersistUploadFeatureHistoryUseCase", FakeUseCase)

    state = {"stages": {}}
    clip = {"clip_idx": 3, "moment": {"score": 65.0, "niche": "storytelling"}}
    upload_row = {"upload_id": 21}

    ok = runner._persist_feature_history_for_clip(
        db_module=object(),
        upload_row=upload_row,
        job_id="job_3",
        clip=clip,
        state=state,
    )

    assert ok is True
    assert captured["upload_id"] == 21
    assert captured["job_id"] == "job_3"
    assert captured["clip_no"] == 3
    assert captured["feature_payload"]["heuristic_score"] == 65.0
