from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


def _parse_dt(value: str) -> datetime:
    text = str(value or "").strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _round3(value: float) -> float:
    return round(float(value), 3)


@dataclass(frozen=True)
class CollectVideoMetricsInput:
    upload_id: int
    job_id: str
    clip_no: int
    youtube_video_id: str


class CollectVideoMetricsUseCase:
    def __init__(self, metrics_port, feedback_repo):
        self._metrics_port = metrics_port
        self._feedback_repo = feedback_repo

    def execute(self, inp: CollectVideoMetricsInput) -> dict:
        raw = self._metrics_port.fetch_video_metrics(inp.youtube_video_id)
        published_at = str(raw.get("published_at") or "")
        fetched_at = str(raw.get("fetched_at") or datetime.now(timezone.utc).isoformat())

        published_dt = _parse_dt(published_at)
        fetched_dt = _parse_dt(fetched_at)
        age_hours = max(0.0, (fetched_dt - published_dt).total_seconds() / 3600.0)

        views = int(raw.get("views") or 0)
        likes = int(raw.get("likes") or 0)
        comments = int(raw.get("comments") or 0)
        interactions = likes + comments
        velocity = 0.0 if age_hours <= 0 else views / age_hours
        engagement_rate = 0.0 if views <= 0 else interactions / views

        return self._feedback_repo.record_upload_performance_snapshot(
            upload_id=int(inp.upload_id),
            job_id=str(inp.job_id),
            clip_no=int(inp.clip_no),
            youtube_video_id=str(inp.youtube_video_id),
            observed_at=fetched_at,
            published_at=published_at,
            age_hours=_round3(age_hours),
            views=views,
            likes=likes,
            comments=comments,
            view_velocity_per_hour=_round3(velocity),
            engagement_rate=_round3(engagement_rate),
        )
