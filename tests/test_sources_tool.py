from types import SimpleNamespace


def test_yt_list_new_uploads_handles_missing_channel_id():
    from bmad_mcp.tools.sources import yt_list_new_uploads

    out = yt_list_new_uploads("", max_results=5)
    assert out["count"] == 0
    assert out["warning"] == "channel_id_missing"
    assert "error" not in out


def test_yt_list_new_uploads_uses_ytdlp_fallback_on_rss_parse_fail(monkeypatch):
    from bmad_mcp.tools import sources

    class _Feed:
        bozo = True
        entries = []
        bozo_exception = Exception("invalid token")

    fake_feedparser = SimpleNamespace(parse=lambda _url: _Feed())
    import sys
    monkeypatch.setitem(sys.modules, "feedparser", fake_feedparser)

    monkeypatch.setattr(
        sources,
        "_yt_dlp_list_channel_uploads",
        lambda cid, max_results=15: {
            "items": [{"source_id": "abc", "url": "https://youtube.com/watch?v=abc", "channel_id": cid}],
            "count": 1,
            "source": "yt_dlp",
        },
    )

    out = sources.yt_list_new_uploads("UC_TEST", max_results=3)
    assert out["count"] == 1
    assert out["source"] == "yt_dlp"
    assert "rss_parse_failed" in out.get("warning", "")
    assert "error" not in out


def test_yt_list_new_uploads_returns_rss_items_when_available(monkeypatch):
    from bmad_mcp.tools import sources

    class _Feed:
        bozo = False
        entries = [
            {
                "yt_videoid": "vid1",
                "title": "Video 1",
                "published": "2026-02-25T00:00:00Z",
            }
        ]

    fake_feedparser = SimpleNamespace(parse=lambda _url: _Feed())
    import sys
    monkeypatch.setitem(sys.modules, "feedparser", fake_feedparser)

    out = sources.yt_list_new_uploads("UC_TEST", max_results=3)
    assert out["count"] == 1
    assert out["source"] == "rss"
    assert out["items"][0]["source_id"] == "vid1"
    assert "error" not in out


def test_yt_list_new_uploads_ranks_items_by_views_and_velocity(monkeypatch):
    from bmad_mcp.tools import sources

    class _Feed:
        bozo = False
        entries = [
            {"yt_videoid": "slow_big", "title": "Slow Big", "published": "2026-03-01T00:00:00Z"},
            {"yt_videoid": "fast_mid", "title": "Fast Mid", "published": "2026-03-06T00:00:00Z"},
            {"yt_videoid": "weak", "title": "Weak", "published": "2026-03-05T00:00:00Z"},
        ]

    fake_feedparser = SimpleNamespace(parse=lambda _url: _Feed())
    import sys
    monkeypatch.setitem(sys.modules, "feedparser", fake_feedparser)
    monkeypatch.setattr(
        sources,
        "_load_source_discovery_settings",
        lambda: {
            "enabled": True,
            "min_views": 500,
            "min_view_velocity": 80.0,
            "min_age_hours": 0.0,
            "max_age_hours": 999.0,
            "fetch_multiplier": 1,
        },
    )
    monkeypatch.setattr(
        sources,
        "_fetch_video_metrics",
        lambda ids: {
            "slow_big": {"views": 10000, "likes": 100, "comments": 10, "duration_sec": 3600, "published_at": "2026-03-01T00:00:00Z"},
            "fast_mid": {"views": 2400, "likes": 60, "comments": 8, "duration_sec": 4200, "published_at": "2026-03-06T00:00:00Z"},
            "weak": {"views": 120, "likes": 1, "comments": 0, "duration_sec": 3800, "published_at": "2026-03-05T00:00:00Z"},
        },
    )
    monkeypatch.setattr(sources, "_utcnow", lambda: __import__("datetime").datetime.fromisoformat("2026-03-06T12:00:00+00:00"))

    out = sources.yt_list_new_uploads("UC_TEST", max_results=3)

    assert out["count"] == 2
    assert [item["source_id"] for item in out["items"]] == ["fast_mid", "slow_big"]
    assert out["items"][0]["views"] == 2400
    assert out["items"][0]["view_velocity_per_hour"] > out["items"][1]["view_velocity_per_hour"]


def test_yt_list_new_uploads_fails_open_when_metrics_unavailable(monkeypatch):
    from bmad_mcp.tools import sources

    class _Feed:
        bozo = False
        entries = [
            {"yt_videoid": "vid1", "title": "Video 1", "published": "2026-03-05T00:00:00Z"},
            {"yt_videoid": "vid2", "title": "Video 2", "published": "2026-03-04T00:00:00Z"},
        ]

    fake_feedparser = SimpleNamespace(parse=lambda _url: _Feed())
    import sys
    monkeypatch.setitem(sys.modules, "feedparser", fake_feedparser)
    monkeypatch.setattr(sources, "_load_source_discovery_settings", lambda: {"enabled": True, "fetch_multiplier": 1})
    monkeypatch.setattr(sources, "_fetch_video_metrics", lambda ids: {})

    out = sources.yt_list_new_uploads("UC_TEST", max_results=2)

    assert out["count"] == 2
    assert [item["source_id"] for item in out["items"]] == ["vid1", "vid2"]


def test_yt_list_new_uploads_returns_empty_when_all_candidates_are_weak(monkeypatch):
    from bmad_mcp.tools import sources

    class _Feed:
        bozo = False
        entries = [
            {"yt_videoid": "weak1", "title": "Weak 1", "published": "2026-03-05T00:00:00Z"},
            {"yt_videoid": "weak2", "title": "Weak 2", "published": "2026-03-04T00:00:00Z"},
        ]

    fake_feedparser = SimpleNamespace(parse=lambda _url: _Feed())
    import sys
    monkeypatch.setitem(sys.modules, "feedparser", fake_feedparser)
    monkeypatch.setattr(
        sources,
        "_load_source_discovery_settings",
        lambda: {
            "enabled": True,
            "min_views": 500,
            "min_view_velocity": 80.0,
            "min_age_hours": 0.0,
            "max_age_hours": 999.0,
            "fetch_multiplier": 1,
        },
    )
    monkeypatch.setattr(
        sources,
        "_fetch_video_metrics",
        lambda ids: {
            "weak1": {"views": 20, "likes": 0, "comments": 0, "duration_sec": 3600, "published_at": "2026-03-05T00:00:00Z"},
            "weak2": {"views": 10, "likes": 0, "comments": 0, "duration_sec": 3600, "published_at": "2026-03-04T00:00:00Z"},
        },
    )
    monkeypatch.setattr(sources, "_utcnow", lambda: __import__("datetime").datetime.fromisoformat("2026-03-06T12:00:00+00:00"))

    out = sources.yt_list_new_uploads("UC_TEST", max_results=2)

    assert out["count"] == 0
    assert out["items"] == []
