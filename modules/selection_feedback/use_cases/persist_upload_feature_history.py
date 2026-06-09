from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PersistUploadFeatureHistoryInput:
    upload_id: int
    job_id: str
    clip_no: int
    source_id: str = ""
    source_video_id: str = ""
    niche: str = ""
    feature_payload: dict = field(default_factory=dict)


class PersistUploadFeatureHistoryUseCase:
    def __init__(self, feedback_repo):
        self._feedback_repo = feedback_repo

    def execute(self, inp: PersistUploadFeatureHistoryInput) -> dict:
        payload = dict(inp.feature_payload or {})
        return self._feedback_repo.record_upload_feature_history(
            upload_id=int(inp.upload_id),
            job_id=str(inp.job_id),
            clip_no=int(inp.clip_no),
            source_id=str(inp.source_id or ""),
            source_video_id=str(inp.source_video_id or ""),
            niche=str(inp.niche or ""),
            heuristic_score=_as_float(payload.get("heuristic_score")),
            final_score=_as_float(payload.get("final_score")),
            transcript_score=_as_float(payload.get("transcript_score")),
            hook_score=_as_float(payload.get("hook_score")),
            broad_audience_score=_as_float(payload.get("broad_audience_score")),
            low_context_risk=_as_float(payload.get("low_context_risk")),
            inside_joke_risk=_as_float(payload.get("inside_joke_risk")),
            humor_score=_as_float(payload.get("humor_score")),
            feature_payload=payload,
        )


def _as_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None
