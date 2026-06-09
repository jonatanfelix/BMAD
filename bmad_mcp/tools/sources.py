"""
BMAD MCP Tools — Source Discovery
RSS feed-based YouTube channel scanner with programmatic performance ranking.
"""
import json
import logging
import math
import re
from typing import Dict, Any, List
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from bmad_mcp import db

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _bmad_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _load_app_config() -> dict:
    try:
        import yaml

        cfg_path = _bmad_root() / "config" / "app_config.yaml"
        if not cfg_path.exists():
            return {}
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _load_source_discovery_settings() -> dict:
    cfg = _load_app_config()
    src_cfg = ((cfg.get("settings") or {}).get("source") or {}) if isinstance(cfg, dict) else {}
    disc = (src_cfg.get("discovery") or {}) if isinstance(src_cfg, dict) else {}
    youtube_cfg = (cfg.get("youtube") or {}) if isinstance(cfg, dict) else {}
    return {
        "enabled": bool(disc.get("enabled", True)),
        "fetch_multiplier": int(disc.get("fetch_multiplier", 3) or 3),
        "min_views": int(disc.get("min_views", 500) or 500),
        "min_view_velocity": float(disc.get("min_view_velocity", 40.0) or 40.0),
        "min_age_hours": float(disc.get("min_age_hours", 1.0) or 1.0),
        "max_age_hours": float(disc.get("max_age_hours", 24.0 * 14) or (24.0 * 14)),
        "min_duration_sec": int(src_cfg.get("min_duration_sec", 0) or 0),
        "credentials_path": str(youtube_cfg.get("credentials_path") or "config/youtube_credentials.json"),
        "active_profile": str(youtube_cfg.get("active_profile") or "default"),
        "profiles": youtube_cfg.get("profiles") or {},
    }


def _parse_timestamp(value: str) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    for candidate in (text, text.replace("Z", "+00:00")):
        try:
            dt = datetime.fromisoformat(candidate)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            pass
    for fmt in ("%Y%m%d", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except Exception:
            pass
    return None


def _parse_duration_to_seconds(text: str) -> int:
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", str(text or "PT0S"))
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def _resolve_credentials_path(settings: dict) -> Path:
    root = _bmad_root()
    profiles = settings.get("profiles") or {}
    active = settings.get("active_profile")
    cred_rel = profiles.get(active) or settings.get("credentials_path")
    p = Path(str(cred_rel))
    return p if p.is_absolute() else root / p


def _fetch_video_metrics(video_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    if not video_ids:
        return {}
    settings = _load_source_discovery_settings()
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except Exception:
        return {}

    cred_path = _resolve_credentials_path(settings)
    if not cred_path.exists():
        return {}

    try:
        creds = Credentials.from_authorized_user_file(
            str(cred_path),
            ["https://www.googleapis.com/auth/youtube.readonly"],
        )
        api = build("youtube", "v3", credentials=creds)
        out: Dict[str, Dict[str, Any]] = {}
        for i in range(0, len(video_ids), 50):
            batch = video_ids[i:i + 50]
            res = api.videos().list(part="snippet,statistics,contentDetails", id=",".join(batch)).execute()
            for item in res.get("items", []):
                stats = item.get("statistics", {})
                snippet = item.get("snippet", {})
                content = item.get("contentDetails", {})
                out[item.get("id", "")] = {
                    "views": int(stats.get("viewCount", "0") or "0"),
                    "likes": int(stats.get("likeCount", "0") or "0"),
                    "comments": int(stats.get("commentCount", "0") or "0"),
                    "duration_sec": _parse_duration_to_seconds(content.get("duration", "PT0S")),
                    "published_at": snippet.get("publishedAt") or "",
                }
        return out
    except Exception:
        return {}


def _score_source_item(item: Dict[str, Any], settings: dict) -> tuple[bool, float, Dict[str, Any]]:
    published = _parse_timestamp(str(item.get("published_at") or ""))
    now = _utcnow()
    age_hours = max(0.01, ((now - published).total_seconds() / 3600.0)) if published else 99999.0
    views = int(item.get("views") or 0)
    likes = int(item.get("likes") or 0)
    comments = int(item.get("comments") or 0)
    duration_sec = int(item.get("duration_sec") or 0)
    velocity = views / max(age_hours, 1.0)
    score = velocity * 10.0 + views * 0.02 + likes * 1.5 + comments * 3.0
    keep = (
        age_hours >= float(settings.get("min_age_hours", 0.0))
        and age_hours <= float(settings.get("max_age_hours", 99999.0))
        and (views >= int(settings.get("min_views", 0)) or velocity >= float(settings.get("min_view_velocity", 0.0)))
        and (duration_sec <= 0 or duration_sec >= int(settings.get("min_duration_sec", 0) or 0))
    )
    return keep, score, {
        "age_hours": round(age_hours, 2),
        "view_velocity_per_hour": round(velocity, 2),
        "performance_score": round(score, 2),
    }


def _rank_and_filter_items(items: List[Dict[str, Any]], max_results: int, settings: dict) -> List[Dict[str, Any]]:
    if not items or not settings.get("enabled", True):
        return items[:max_results]
    metrics = _fetch_video_metrics([str(x.get("source_id") or "") for x in items if str(x.get("source_id") or "")])
    if not metrics:
        return items[:max_results]

    kept = []
    for item in items:
        enriched = dict(item)
        enriched.update(metrics.get(str(item.get("source_id") or ""), {}))
        keep, score, extra = _score_source_item(enriched, settings)
        enriched.update(extra)
        if keep:
            kept.append(enriched)

    if not kept:
        return []

    kept.sort(
        key=lambda x: (
            float(x.get("performance_score") or 0.0),
            float(x.get("view_velocity_per_hour") or 0.0),
            int(x.get("views") or 0),
            str(x.get("published_at") or ""),
        ),
        reverse=True,
    )
    return kept[:max_results]


def _yt_dlp_list_channel_uploads(channel_id: str, max_results: int = 15) -> Dict[str, Any]:
    """Fallback discovery via yt-dlp when RSS is unavailable."""
    url = f"https://www.youtube.com/channel/{channel_id}/videos"
    cmd = [
        "yt-dlp",
        "--flat-playlist",
        "--dump-single-json",
        "--playlist-end",
        str(max(1, int(max_results))),
        "--no-warnings",
        "--ignore-errors",
        url,
    ]

    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=35)
        raw = (p.stdout or "").strip()
        if p.returncode != 0 and not raw:
            return {
                "items": [],
                "count": 0,
                "source": "yt_dlp",
                "warning": (p.stderr or p.stdout or "yt_dlp_failed").strip()[:240],
            }

        obj = None
        for line in raw.splitlines()[::-1]:
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                try:
                    obj = json.loads(line)
                    break
                except Exception:
                    continue
        if obj is None and raw.startswith("{") and raw.endswith("}"):
            obj = json.loads(raw)

        if not isinstance(obj, dict):
            return {
                "items": [],
                "count": 0,
                "source": "yt_dlp",
                "warning": "yt_dlp_no_json",
            }

        items = []
        for e in (obj.get("entries") or [])[:max_results]:
            if not isinstance(e, dict):
                continue
            vid = str(e.get("id") or "").strip()
            if not vid:
                continue
            items.append({
                "source_id": vid,
                "url": f"https://www.youtube.com/watch?v={vid}",
                "title": e.get("title", "") or "",
                "published_at": e.get("upload_date", "") or "",
                "channel_id": channel_id,
            })

        return {"items": items, "count": len(items), "source": "yt_dlp"}

    except FileNotFoundError:
        return {"items": [], "count": 0, "source": "yt_dlp", "warning": "yt_dlp_not_found"}
    except Exception as e:
        return {"items": [], "count": 0, "source": "yt_dlp", "warning": f"yt_dlp_exception: {e}"}


def yt_list_new_uploads(
    channel_id: str,
    max_results: int = 15,
) -> Dict[str, Any]:
    """
    Fetch recent videos from a YouTube channel via RSS feed.
    Free, no API quota needed.
    """
    channel_id = str(channel_id or "").strip()
    if not channel_id:
        return {"items": [], "count": 0, "warning": "channel_id_missing"}

    settings = _load_source_discovery_settings()
    raw_limit = max(int(max_results or 15), 1) * max(int(settings.get("fetch_multiplier", 1) or 1), 1)

    try:
        import feedparser
    except ImportError:
        fb = _yt_dlp_list_channel_uploads(channel_id, max_results=raw_limit)
        fb["items"] = _rank_and_filter_items(fb.get("items", []), max_results=max_results, settings=settings)
        fb["count"] = len(fb.get("items", []))
        fb["warning"] = f"feedparser_not_installed; {fb.get('warning', '').strip()}".strip("; ")
        return fb

    feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"

    try:
        feed = feedparser.parse(feed_url)
        if feed.bozo and not feed.entries:
            fb = _yt_dlp_list_channel_uploads(channel_id, max_results=raw_limit)
            fb["items"] = _rank_and_filter_items(fb.get("items", []), max_results=max_results, settings=settings)
            fb["count"] = len(fb.get("items", []))
            fb["warning"] = f"rss_parse_failed: {str(feed.bozo_exception)[:180]}"
            return fb

        items = []
        for entry in feed.entries[:raw_limit]:
            video_id = entry.get("yt_videoid", "")
            items.append({
                "source_id": video_id,
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "title": entry.get("title", ""),
                "published_at": entry.get("published", ""),
                "channel_id": channel_id,
            })

        if items:
            items = _rank_and_filter_items(items, max_results=max_results, settings=settings)
            return {"items": items, "count": len(items), "source": "rss"}

        fb = _yt_dlp_list_channel_uploads(channel_id, max_results=raw_limit)
        fb["items"] = _rank_and_filter_items(fb.get("items", []), max_results=max_results, settings=settings)
        fb["count"] = len(fb.get("items", []))
        fb["warning"] = f"rss_empty_for_channel: {channel_id}"
        return fb

    except Exception as e:
        fb = _yt_dlp_list_channel_uploads(channel_id, max_results=raw_limit)
        fb["items"] = _rank_and_filter_items(fb.get("items", []), max_results=max_results, settings=settings)
        fb["count"] = len(fb.get("items", []))
        fb["warning"] = f"rss_fetch_failed: {str(e)[:180]}"
        return fb


def bmad_register_sources(sources: List[Dict]) -> Dict[str, Any]:
    """Register source videos in DB, dedup by source_id."""
    registered = 0
    skipped = 0
    for s in sources:
        is_new = db.register_source(
            source_id=s["source_id"],
            url=s["url"],
            channel_id=s.get("channel_id"),
            title=s.get("title"),
            published_at=s.get("published_at"),
        )
        if is_new:
            registered += 1
        else:
            skipped += 1

    return {"registered": registered, "skipped_existing": skipped}
