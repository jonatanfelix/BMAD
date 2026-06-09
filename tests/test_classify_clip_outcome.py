def test_classify_clip_outcome_marks_winner_for_strong_velocity_and_engagement():
    from modules.selection_feedback.use_cases.classify_clip_outcome import (
        ClassifyClipOutcomeInput,
        ClassifyClipOutcomeUseCase,
    )

    class FakeRepo:
        def __init__(self):
            self.saved = None

        def list_upload_performance_snapshots(self, upload_id: int):
            return [{
                "upload_id": upload_id,
                "job_id": "job_1",
                "clip_no": 1,
                "youtube_video_id": "abc123",
                "age_hours": 3.0,
                "view_velocity_per_hour": 180.0,
                "engagement_rate": 0.14,
            }]

        def record_upload_outcome(self, **kwargs):
            self.saved = kwargs
            return kwargs

    repo = FakeRepo()
    use_case = ClassifyClipOutcomeUseCase(feedback_repo=repo)

    result = use_case.execute(ClassifyClipOutcomeInput(upload_id=7))

    assert result["label"] == "winner"
    assert result["confidence"] >= 0.8
    assert "strong_velocity" in result["reason"]
    assert repo.saved["upload_id"] == 7


def test_classify_clip_outcome_marks_loser_for_weak_velocity_and_engagement():
    from modules.selection_feedback.use_cases.classify_clip_outcome import (
        ClassifyClipOutcomeInput,
        ClassifyClipOutcomeUseCase,
    )

    class FakeRepo:
        def list_upload_performance_snapshots(self, upload_id: int):
            return [{
                "upload_id": upload_id,
                "job_id": "job_2",
                "clip_no": 2,
                "youtube_video_id": "def456",
                "age_hours": 4.0,
                "view_velocity_per_hour": 18.0,
                "engagement_rate": 0.01,
            }]

        def record_upload_outcome(self, **kwargs):
            return kwargs

    use_case = ClassifyClipOutcomeUseCase(feedback_repo=FakeRepo())
    result = use_case.execute(ClassifyClipOutcomeInput(upload_id=8))

    assert result["label"] == "loser"
    assert result["confidence"] >= 0.75
    assert "weak_velocity" in result["reason"]


def test_classify_clip_outcome_marks_insufficient_data_when_snapshot_too_early():
    from modules.selection_feedback.use_cases.classify_clip_outcome import (
        ClassifyClipOutcomeInput,
        ClassifyClipOutcomeUseCase,
    )

    class FakeRepo:
        def list_upload_performance_snapshots(self, upload_id: int):
            return [{
                "upload_id": upload_id,
                "job_id": "job_3",
                "clip_no": 3,
                "youtube_video_id": "ghi789",
                "age_hours": 0.5,
                "view_velocity_per_hour": 500.0,
                "engagement_rate": 0.25,
            }]

        def record_upload_outcome(self, **kwargs):
            return kwargs

    use_case = ClassifyClipOutcomeUseCase(feedback_repo=FakeRepo())
    result = use_case.execute(ClassifyClipOutcomeInput(upload_id=9, min_age_hours=2.0))

    assert result["label"] == "insufficient_data"
    assert result["confidence"] == 0.0
    assert result["reason"] == "min_age_not_reached"
