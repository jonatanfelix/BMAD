def test_collect_video_metrics_use_case_computes_velocity_and_persists_snapshot(monkeypatch):
    from modules.selection_feedback.use_cases.collect_video_metrics import (
        CollectVideoMetricsInput,
        CollectVideoMetricsUseCase,
    )

    saved = {}

    class FakeMetricsPort:
        def fetch_video_metrics(self, youtube_video_id: str):
            return {
                "youtube_video_id": youtube_video_id,
                "published_at": "2026-03-08T09:00:00",
                "fetched_at": "2026-03-08T11:00:00",
                "views": 240,
                "likes": 24,
                "comments": 6,
            }

    class FakeRepo:
        def record_upload_performance_snapshot(self, **kwargs):
            saved.update(kwargs)
            return kwargs

    use_case = CollectVideoMetricsUseCase(metrics_port=FakeMetricsPort(), feedback_repo=FakeRepo())
    result = use_case.execute(
        CollectVideoMetricsInput(
            upload_id=5,
            job_id="job_1",
            clip_no=2,
            youtube_video_id="abc123",
        )
    )

    assert result["upload_id"] == 5
    assert result["views"] == 240
    assert result["age_hours"] == 2.0
    assert result["view_velocity_per_hour"] == 120.0
    assert result["engagement_rate"] == 0.125
    assert saved["youtube_video_id"] == "abc123"


def test_youtube_metrics_adapter_parses_statistics_from_api_response():
    from modules.selection_feedback.adapters.youtube_metrics_adapter import YouTubeMetricsAdapter

    class FakeRequest:
        def execute(self):
            return {
                "items": [
                    {
                        "id": "abc123",
                        "snippet": {"publishedAt": "2026-03-08T09:00:00Z"},
                        "statistics": {
                            "viewCount": "240",
                            "likeCount": "24",
                            "commentCount": "6",
                        },
                    }
                ]
            }

    class FakeVideos:
        def list(self, **kwargs):
            assert kwargs["id"] == "abc123"
            assert kwargs["part"] == "statistics,snippet"
            return FakeRequest()

    class FakeYoutube:
        def videos(self):
            return FakeVideos()

    adapter = YouTubeMetricsAdapter(lambda: FakeYoutube())
    data = adapter.fetch_video_metrics("abc123")

    assert data["youtube_video_id"] == "abc123"
    assert data["views"] == 240
    assert data["likes"] == 24
    assert data["comments"] == 6
    assert data["published_at"] == "2026-03-08T09:00:00Z"
