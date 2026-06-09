def test_youtube_uploader_sets_upload_limit_lock(monkeypatch, tmp_path):
    import modules.youtube_uploader as yu
    import bmad_mcp.db as mcp_db

    class FakeResp:
        status = 400

    class FakeHttpError(Exception):
        def __init__(self):
            self.resp = FakeResp()
            self.content = (
                b'{"error":{"errors":[{"reason":"uploadLimitExceeded","message":"x"}],"code":400,"message":"x"}}'
            )

    # Patch HttpError symbol used in youtube_uploader
    monkeypatch.setattr(yu, "HttpError", FakeHttpError)

    called = {"set": 0}

    def fake_set_lock(key, owner, ttl_seconds):
        if key == "yt_upload_limit_exceeded":
            called["set"] += 1
        return {"key": key}

    monkeypatch.setattr(mcp_db, "set_lock", fake_set_lock)
    monkeypatch.setattr(mcp_db, "seconds_until_local_midnight", lambda: 10)

    uploader = yu.YouTubeUploader({"youtube": {"enabled": True}}, profile="default")
    uploader.youtube = type("Y", (), {"videos": lambda self: None})()  # avoid init

    # Force upload_video to hit HttpError handling
    def raise_http(*a, **k):
        raise FakeHttpError()

    uploader._init_youtube = lambda: None
    uploader.youtube = type("YT", (), {"videos": lambda self: type("V", (), {"insert": lambda *a, **k: type("R", (), {"next_chunk": raise_http})()})()})()

    p = tmp_path / "x.mp4"
    p.write_bytes(b"x")
    res = uploader.upload_video(str(p), "t", "d")
    assert res["success"] is False
    assert called["set"] == 1
