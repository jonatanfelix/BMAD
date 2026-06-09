def test_daily_quota_run_pauses_source_discovery_when_uploads_blocked(monkeypatch):
    from bmad_mcp.tools import orchestration

    monkeypatch.setattr(orchestration.db, "acquire_lock", lambda *args, **kwargs: True)
    monkeypatch.setattr(orchestration.db, "release_lock", lambda *args, **kwargs: None)
    monkeypatch.setattr(orchestration.db, "get_daily_quota", lambda date=None: {"uploaded_count": 0, "target": 5})
    monkeypatch.setattr(
        orchestration,
        "_drain_pending_uploads",
        lambda max_uploads, upload_privacy: {
            "tried": 1,
            "uploaded": 0,
            "deferred": 1,
            "failed": 0,
            "items": [{"job_id": "job_x", "clip_no": 1, "decision": "DEFERRED", "reason": "Outside upload window"}],
            "stopped_status": "SCHEDULE_WINDOW_CLOSED",
            "stopped_reason": "Outside upload window",
        },
    )

    called = {"sources": False}

    def fail_if_called(*args, **kwargs):
        called["sources"] = True
        raise AssertionError("source discovery should not run when upload intake is blocked")

    monkeypatch.setattr(orchestration, "yt_list_new_uploads", fail_if_called)
    monkeypatch.setattr(orchestration.db, "get_unprocessed_sources", fail_if_called)

    result = orchestration.bmad_daily_quota_run(target_uploads=5, source_channel_id="channel_x")

    assert called["sources"] is False
    assert result["message"] == "Upload intake paused"
    assert result["pending_uploads"]["stopped_status"] == "SCHEDULE_WINDOW_CLOSED"


def test_daily_quota_run_stops_intake_when_uploaded_plus_pending_meet_target(monkeypatch):
    from bmad_mcp.tools import orchestration

    monkeypatch.setattr(orchestration.db, "acquire_lock", lambda *args, **kwargs: True)
    monkeypatch.setattr(orchestration.db, "release_lock", lambda *args, **kwargs: None)
    monkeypatch.setattr(orchestration.db, "get_daily_quota", lambda date=None: {"uploaded_count": 2, "target": 5})
    monkeypatch.setattr(
        orchestration,
        "_drain_pending_uploads",
        lambda max_uploads, upload_privacy: {
            "tried": 0,
            "uploaded": 0,
            "deferred": 0,
            "failed": 0,
            "items": [],
        },
    )
    monkeypatch.setattr(orchestration.db, "list_pending_uploads", lambda limit=1000: [
        {"job_id": "job_1", "clip_no": 1},
        {"job_id": "job_2", "clip_no": 1},
        {"job_id": "job_3", "clip_no": 1},
    ])

    called = {"sources": False}

    def fail_if_called(*args, **kwargs):
        called["sources"] = True
        raise AssertionError("source discovery should not run when ready inventory already meets target")

    monkeypatch.setattr(orchestration, "yt_list_new_uploads", fail_if_called)
    monkeypatch.setattr(orchestration.db, "get_unprocessed_sources", fail_if_called)

    result = orchestration.bmad_daily_quota_run(target_uploads=5, source_channel_id="channel_x")

    assert called["sources"] is False
    assert result["message"] == "Daily target already covered by ready inventory"
    assert result["pending_upload_inventory"]["queued"] == 3


def test_daily_quota_run_pauses_source_discovery_when_schedule_closed_without_pending_uploads(monkeypatch):
    from bmad_mcp.tools import orchestration

    monkeypatch.setattr(orchestration.db, "acquire_lock", lambda *args, **kwargs: True)
    monkeypatch.setattr(orchestration.db, "release_lock", lambda *args, **kwargs: None)
    monkeypatch.setattr(orchestration.db, "get_daily_quota", lambda date=None: {"uploaded_count": 0, "target": 5})
    monkeypatch.setattr(
        orchestration,
        "_drain_pending_uploads",
        lambda max_uploads, upload_privacy: {
            "tried": 0,
            "uploaded": 0,
            "deferred": 0,
            "failed": 0,
            "items": [],
        },
    )
    monkeypatch.setattr(orchestration.db, "list_pending_uploads", lambda limit=1000: [])
    monkeypatch.setattr(
        orchestration,
        "_check_source_intake_schedule",
        lambda uploaded_count, daily_target: {
            "allowed": False,
            "status": "SCHEDULE_WINDOW_CLOSED",
            "reason": "Outside upload window",
        },
        raising=False,
    )

    called = {"sources": False}

    def fail_if_called(*args, **kwargs):
        called["sources"] = True
        raise AssertionError("source discovery should not run while schedule is closed")

    monkeypatch.setattr(orchestration, "yt_list_new_uploads", fail_if_called)
    monkeypatch.setattr(orchestration.db, "get_unprocessed_sources", fail_if_called)

    result = orchestration.bmad_daily_quota_run(target_uploads=5, source_channel_id="channel_x")

    assert called["sources"] is False
    assert result["message"] == "Upload intake paused"
    assert result["pending_uploads"]["stopped_status"] == "SCHEDULE_WINDOW_CLOSED"
    assert result["pending_uploads"]["stopped_reason"] == "Outside upload window"
