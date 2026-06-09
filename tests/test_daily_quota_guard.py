import types


def test_upload_tool_blocks_when_quota_reached(monkeypatch, tmp_path):
    # Import inside test for easier monkeypatching
    from bmad_mcp.tools import upload as upload_tool

    # Force quota reached
    monkeypatch.setattr(
        upload_tool.db,
        "get_daily_quota",
        lambda date=None: {"uploaded_count": 5, "target": 5},
    )

    # Ensure idempotency doesn't short-circuit
    monkeypatch.setattr(upload_tool.db, "check_upload_exists", lambda job_id, clip_no: None)

    # If quota is reached, we should not even attempt to init uploader; so make JOBS_DIR exist
    job_id = "job_test"
    jd = tmp_path / job_id
    jd.mkdir(parents=True, exist_ok=True)
    (jd / "output_vertical_1.mp4").write_bytes(b"fake")

    monkeypatch.setattr(upload_tool, "JOBS_DIR", tmp_path)

    res = upload_tool.bmad_upload_clip_to_youtube(
        job_id=job_id,
        clip_no=1,
        title="t",
        description="d",
        tags=[],
        privacy="private",
    )
    assert res["status"] == "QUOTA_REACHED"
