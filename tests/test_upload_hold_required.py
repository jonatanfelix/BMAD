def test_upload_tool_returns_hold_when_model_metadata_rejects(monkeypatch, tmp_path):
    from bmad_mcp.tools import upload as upload_tool

    job_id = "job_hold_required"
    jd = tmp_path / job_id
    jd.mkdir(parents=True, exist_ok=True)
    (jd / "output_vertical_1.mp4").write_bytes(b"fake")

    monkeypatch.setattr(upload_tool, "JOBS_DIR", tmp_path)
    monkeypatch.setattr(upload_tool.db, "check_upload_exists", lambda job_id, clip_no: None)
    monkeypatch.setattr(upload_tool.db, "get_daily_quota", lambda date=None: {"uploaded_count": 0, "target": 5})
    monkeypatch.setattr(upload_tool.db, "is_upload_cooldown_active", lambda min_interval: {"active": False})
    monkeypatch.setattr(upload_tool.db, "acquire_lock", lambda *args, **kwargs: True)
    monkeypatch.setattr(upload_tool.db, "release_lock", lambda *args, **kwargs: None)
    monkeypatch.setattr(upload_tool.db, "set_daily_quota_target", lambda *args, **kwargs: None)
    monkeypatch.setattr(upload_tool, "_schedule_window_check", lambda *args, **kwargs: {"allowed": True})
    monkeypatch.setattr("modules.upload_quality_gate.evaluate_clip_for_upload", lambda *args, **kwargs: (True, [], {}))

    cfg = {
        "youtube": {"enabled": True, "daily_quota_target": 5, "seo_generation": {"enabled": True}},
        "settings": {"upload_gate": {"enabled": False}},
    }
    monkeypatch.setattr(upload_tool.yaml, "safe_load", lambda _: cfg)

    monkeypatch.setattr(
        "modules.youtube_uploader.generate_seo_metadata",
        lambda *args, **kwargs: {"ok": False, "status": "HOLD_REQUIRED", "error": "Model reviewer rejected all variants"},
    )

    class DummyUploader:
        def __init__(self, *args, **kwargs):
            raise AssertionError("uploader should not be initialized when metadata is held")

    monkeypatch.setattr("modules.youtube_uploader.YouTubeUploader", DummyUploader)

    res = upload_tool.bmad_upload_clip_to_youtube(
        job_id=job_id,
        clip_no=1,
        title="",
        description="",
        tags=[],
        privacy="public",
    )

    assert res["status"] == "HOLD_REQUIRED"
    assert "rejected" in res["error"].lower()
