from __future__ import annotations

from modules.selection_feedback.use_cases.collect_video_metrics import (
    CollectVideoMetricsInput,
    CollectVideoMetricsUseCase,
)
from modules.selection_feedback.use_cases.classify_clip_outcome import (
    ClassifyClipOutcomeInput,
    ClassifyClipOutcomeUseCase,
)
from modules.selection_feedback.use_cases.recommend_weight_updates import (
    RecommendWeightUpdatesInput,
    RecommendWeightUpdatesUseCase,
)


def run_selection_feedback_cycle(config: dict, db_module, metrics_port=None) -> dict:
    uploads = list(db_module.list_uploads(limit=50) or [])
    collected = 0
    classified = 0

    if metrics_port is not None:
        collect_use_case = CollectVideoMetricsUseCase(metrics_port=metrics_port, feedback_repo=db_module)
    else:
        collect_use_case = None
    classify_use_case = ClassifyClipOutcomeUseCase(feedback_repo=db_module)

    for upload in uploads:
        upload_id = int(upload.get("upload_id") or 0)
        if upload_id <= 0:
            continue
        snapshots = db_module.list_upload_performance_snapshots(upload_id)
        if not snapshots and collect_use_case is not None:
            collect_use_case.execute(
                CollectVideoMetricsInput(
                    upload_id=upload_id,
                    job_id=str(upload.get("job_id") or ""),
                    clip_no=int(upload.get("clip_no") or 0),
                    youtube_video_id=str(upload.get("youtube_video_id") or ""),
                )
            )
            collected += 1

        if db_module.get_upload_outcome(upload_id) is None:
            classify_use_case.execute(ClassifyClipOutcomeInput(upload_id=upload_id))
            classified += 1

    outcomes = list(db_module.list_upload_outcomes() or [])
    features = list(db_module.list_upload_feature_history() or [])
    signal_deltas = _build_signal_deltas(outcomes, features)
    recommendations = []
    if signal_deltas:
        recommend_use_case = RecommendWeightUpdatesUseCase(feedback_repo=db_module)
        recommendations = recommend_use_case.execute(
            RecommendWeightUpdatesInput(
                scope="global",
                sample_size=_winner_loser_sample_size(outcomes),
                signal_deltas=signal_deltas,
            )
        )

    return {
        "processed_uploads": len(uploads),
        "collected": collected,
        "classified": classified,
        "recommendations": len(recommendations),
    }


def _winner_loser_sample_size(outcomes: list[dict]) -> int:
    return sum(1 for row in outcomes if str(row.get("label") or "") in {"winner", "loser"})


def _build_signal_deltas(outcomes: list[dict], features: list[dict]) -> dict[str, float]:
    outcome_by_upload = {int(row.get("upload_id") or 0): str(row.get("label") or "") for row in outcomes}
    winner_rows = []
    loser_rows = []
    for feat in features:
        upload_id = int(feat.get("upload_id") or 0)
        label = outcome_by_upload.get(upload_id)
        if label == "winner":
            winner_rows.append(feat)
        elif label == "loser":
            loser_rows.append(feat)

    if not winner_rows or not loser_rows:
        return {}

    return {
        "broad_audience": _avg(winner_rows, "broad_audience_score") - _avg(loser_rows, "broad_audience_score"),
        "low_context_penalty": _avg(loser_rows, "low_context_risk") - _avg(winner_rows, "low_context_risk"),
        "inside_joke_penalty": _avg(loser_rows, "inside_joke_risk") - _avg(winner_rows, "inside_joke_risk"),
        "humor": _avg(winner_rows, "humor_score") - _avg(loser_rows, "humor_score"),
    }


def _avg(rows: list[dict], key: str) -> float:
    vals = []
    for row in rows:
        try:
            vals.append(float(row.get(key) or 0.0))
        except Exception:
            continue
    if not vals:
        return 0.0
    return sum(vals) / len(vals)
