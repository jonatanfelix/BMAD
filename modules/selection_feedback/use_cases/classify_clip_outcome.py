from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ClassifyClipOutcomeInput:
    upload_id: int
    min_age_hours: float = 2.0
    winner_velocity_threshold: float = 120.0
    winner_engagement_threshold: float = 0.08
    loser_velocity_threshold: float = 30.0
    loser_engagement_threshold: float = 0.03


class ClassifyClipOutcomeUseCase:
    def __init__(self, feedback_repo):
        self._feedback_repo = feedback_repo

    def execute(self, inp: ClassifyClipOutcomeInput) -> dict:
        snapshots = self._feedback_repo.list_upload_performance_snapshots(int(inp.upload_id)) or []
        if not snapshots:
            return self._feedback_repo.record_upload_outcome(
                upload_id=int(inp.upload_id),
                job_id="",
                clip_no=0,
                youtube_video_id="",
                label="insufficient_data",
                confidence=0.0,
                baseline_percentile=0.0,
                reason="no_snapshots",
            )

        latest = sorted(
            snapshots,
            key=lambda x: (float(x.get("age_hours") or 0.0), float(x.get("view_velocity_per_hour") or 0.0)),
            reverse=True,
        )[0]

        age_hours = float(latest.get("age_hours") or 0.0)
        velocity = float(latest.get("view_velocity_per_hour") or 0.0)
        engagement = float(latest.get("engagement_rate") or 0.0)

        if age_hours < float(inp.min_age_hours):
            label = "insufficient_data"
            confidence = 0.0
            reason = "min_age_not_reached"
        elif velocity >= float(inp.winner_velocity_threshold) and engagement >= float(inp.winner_engagement_threshold):
            label = "winner"
            confidence = 0.9 if engagement >= (float(inp.winner_engagement_threshold) * 1.5) else 0.8
            reason = "strong_velocity+strong_engagement"
        elif velocity <= float(inp.loser_velocity_threshold) and engagement <= float(inp.loser_engagement_threshold):
            label = "loser"
            confidence = 0.85 if velocity <= (float(inp.loser_velocity_threshold) * 0.66) else 0.75
            reason = "weak_velocity+weak_engagement"
        else:
            label = "neutral"
            confidence = 0.55
            reason = "mixed_signals"

        return self._feedback_repo.record_upload_outcome(
            upload_id=int(latest.get("upload_id") or inp.upload_id),
            job_id=str(latest.get("job_id") or ""),
            clip_no=int(latest.get("clip_no") or 0),
            youtube_video_id=str(latest.get("youtube_video_id") or ""),
            label=label,
            confidence=round(float(confidence), 3),
            baseline_percentile=0.0,
            reason=reason,
        )
