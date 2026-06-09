def test_health_check_reports_youtube_quota_lock(monkeypatch):
    import bmad_cli

    # Force a quota lock
    monkeypatch.setattr(bmad_cli.db, "get_lock", lambda key: {"key": key, "owner": "quotaExceeded", "expires_at": "2099-01-01T00:00:00"} if key == "yt_quota_exceeded" else None)

    res = bmad_cli.bmad_health_check()
    yt = res["checks"]["youtube_upload"]
    assert yt["status"] == "ERROR"
    assert yt["reason"] == "quotaExceeded"


def test_health_check_reports_youtube_upload_limit_lock(monkeypatch):
    import bmad_cli

    def fake_get_lock(key):
        if key == "yt_upload_limit_exceeded":
            return {"key": key, "owner": "uploadLimitExceeded", "expires_at": "2099-01-01T00:00:00"}
        return None

    monkeypatch.setattr(bmad_cli.db, "get_lock", fake_get_lock)

    res = bmad_cli.bmad_health_check()
    yt = res["checks"]["youtube_upload"]
    assert yt["status"] == "ERROR"
    assert yt["reason"] == "uploadLimitExceeded"
