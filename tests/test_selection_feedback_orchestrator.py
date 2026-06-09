def test_run_selection_feedback_cycle_collects_classifies_and_recommends(monkeypatch):
    from modules.selection_feedback import orchestrator as mod

    class FakeDb:
        def list_uploads(self, date=None, limit=50):
            return [{"upload_id": 5, "job_id": "job_1", "clip_no": 2, "youtube_video_id": "abc123"}]

        def list_upload_performance_snapshots(self, upload_id):
            return []

        def get_upload_outcome(self, upload_id):
            return None

        def list_upload_outcomes(self):
            return [{"upload_id": 5, "label": "winner"}, {"upload_id": 6, "label": "loser"}]

        def list_upload_feature_history(self, upload_id=None, job_id=None):
            return [
                {"upload_id": 5, "broad_audience_score": 0.82, "low_context_risk": 0.1, "inside_joke_risk": 0.05, "humor_score": 0.1},
                {"upload_id": 6, "broad_audience_score": 0.52, "low_context_risk": 0.32, "inside_joke_risk": 0.21, "humor_score": 0.08},
            ]

    calls = {"collect": 0, "classify": 0, "recommend": 0}

    class FakeCollectUseCase:
        def __init__(self, metrics_port, feedback_repo):
            pass

        def execute(self, inp):
            calls["collect"] += 1
            return {"upload_id": inp.upload_id}

    class FakeClassifyUseCase:
        def __init__(self, feedback_repo):
            pass

        def execute(self, inp):
            calls["classify"] += 1
            return {"upload_id": inp.upload_id, "label": "winner"}

    class FakeRecommendUseCase:
        def __init__(self, feedback_repo):
            pass

        def execute(self, inp):
            calls["recommend"] += 1
            return [{"dimension": "broad_audience", "direction": "increase"}]

    monkeypatch.setattr(mod, "CollectVideoMetricsUseCase", FakeCollectUseCase)
    monkeypatch.setattr(mod, "ClassifyClipOutcomeUseCase", FakeClassifyUseCase)
    monkeypatch.setattr(mod, "RecommendWeightUpdatesUseCase", FakeRecommendUseCase)

    result = mod.run_selection_feedback_cycle(config={}, db_module=FakeDb(), metrics_port=object())

    assert result["processed_uploads"] == 1
    assert result["collected"] == 1
    assert result["classified"] == 1
    assert result["recommendations"] == 1
    assert calls == {"collect": 1, "classify": 1, "recommend": 1}
