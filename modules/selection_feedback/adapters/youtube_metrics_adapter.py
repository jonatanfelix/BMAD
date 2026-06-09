from __future__ import annotations

from datetime import datetime, timezone


class YouTubeMetricsAdapter:
    def __init__(self, youtube_client_factory):
        self._youtube_client_factory = youtube_client_factory

    def fetch_video_metrics(self, youtube_video_id: str) -> dict:
        youtube = self._youtube_client_factory()
        request = youtube.videos().list(id=str(youtube_video_id), part="statistics,snippet")
        response = request.execute()
        items = response.get("items") or []
        if not items:
            raise ValueError(f"Video not found: {youtube_video_id}")

        item = items[0]
        snippet = item.get("snippet") or {}
        statistics = item.get("statistics") or {}
        return {
            "youtube_video_id": str(item.get("id") or youtube_video_id),
            "published_at": str(snippet.get("publishedAt") or ""),
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "views": int(statistics.get("viewCount") or 0),
            "likes": int(statistics.get("likeCount") or 0),
            "comments": int(statistics.get("commentCount") or 0),
        }
