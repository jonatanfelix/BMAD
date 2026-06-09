def test_recommend_weight_updates_generates_bounded_increase_for_broad_audience_signal():
    from modules.selection_feedback.use_cases.recommend_weight_updates import (
        RecommendWeightUpdatesInput,
        RecommendWeightUpdatesUseCase,
    )

    saved = []

    class FakeRepo:
        def record_selection_weight_recommendation(self, **kwargs):
            saved.append(kwargs)
            return kwargs

    use_case = RecommendWeightUpdatesUseCase(feedback_repo=FakeRepo())
    result = use_case.execute(
        RecommendWeightUpdatesInput(
            scope="global",
            sample_size=14,
            signal_deltas={
                "broad_audience": 0.22,
                "low_context_penalty": -0.05,
            },
        )
    )

    assert len(result) == 1
    assert result[0]["dimension"] == "broad_audience"
    assert result[0]["direction"] == "increase"
    assert result[0]["delta"] <= 0.03
    assert saved[0]["scope"] == "global"


def test_recommend_weight_updates_generates_penalty_recommendation_for_low_context_failures():
    from modules.selection_feedback.use_cases.recommend_weight_updates import (
        RecommendWeightUpdatesInput,
        RecommendWeightUpdatesUseCase,
    )

    class FakeRepo:
        def record_selection_weight_recommendation(self, **kwargs):
            return kwargs

    use_case = RecommendWeightUpdatesUseCase(feedback_repo=FakeRepo())
    result = use_case.execute(
        RecommendWeightUpdatesInput(
            scope="niche:podcast",
            sample_size=18,
            signal_deltas={
                "low_context_penalty": 0.19,
                "inside_joke_penalty": 0.16,
            },
        )
    )

    dims = {item["dimension"]: item for item in result}
    assert dims["low_context_penalty"]["direction"] == "increase"
    assert dims["inside_joke_penalty"]["direction"] == "increase"


def test_recommend_weight_updates_returns_empty_when_sample_too_small():
    from modules.selection_feedback.use_cases.recommend_weight_updates import (
        RecommendWeightUpdatesInput,
        RecommendWeightUpdatesUseCase,
    )

    class FakeRepo:
        def record_selection_weight_recommendation(self, **kwargs):
            raise AssertionError("should not save recommendation for tiny sample")

    use_case = RecommendWeightUpdatesUseCase(feedback_repo=FakeRepo())
    result = use_case.execute(
        RecommendWeightUpdatesInput(
            scope="global",
            sample_size=4,
            signal_deltas={"broad_audience": 0.5},
        )
    )

    assert result == []
