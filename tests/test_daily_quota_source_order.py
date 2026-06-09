def test_daily_quota_run_prefers_ranked_discovery_order(monkeypatch):
    from bmad_mcp.tools import orchestration

    seen = []

    monkeypatch.setattr(orchestration.db, "acquire_lock", lambda *args, **kwargs: True)
    monkeypatch.setattr(orchestration.db, "release_lock", lambda *args, **kwargs: None)
    monkeypatch.setattr(orchestration.db, "get_daily_quota", lambda date=None: {"uploaded_count": 0, "target": 5})
    monkeypatch.setattr(orchestration, "_drain_pending_uploads", lambda max_uploads, upload_privacy: {"tried": 0, "uploaded": 0, "deferred": 0, "held": 0, "failed": 0, "items": []})
    monkeypatch.setattr(
        orchestration,
        "yt_list_new_uploads",
        lambda *args, **kwargs: {
            "items": [
                {"source_id": "ranked_a", "url": "https://youtube.com/watch?v=a", "channel_id": "UC_TEST"},
                {"source_id": "ranked_b", "url": "https://youtube.com/watch?v=b", "channel_id": "UC_TEST"},
            ]
        },
    )
    monkeypatch.setattr(orchestration, "bmad_register_sources", lambda *args, **kwargs: None)
    monkeypatch.setattr(orchestration.db, "get_source", lambda sid: {"source_id": sid, "url": f"https://youtube.com/watch?v={sid[-1]}", "attempts": 0, "status": "NEW"})
    monkeypatch.setattr(orchestration.db, "get_unprocessed_sources", lambda limit=20: [{"source_id": "old_z", "url": "https://youtube.com/watch?v=z", "attempts": 0}])
    monkeypatch.setattr(orchestration, "bmad_submit_job", lambda url: seen.append(url) or {"job_id": "job_x"})
    monkeypatch.setattr(orchestration.db, "update_source_status", lambda *args, **kwargs: None)
    monkeypatch.setattr(orchestration.db, "update_job_status", lambda *args, **kwargs: None)
    monkeypatch.setattr(orchestration, "bmad_wait_for_job", lambda *args, **kwargs: {"final_state": "TIMEOUT"})

    orchestration.bmad_daily_quota_run(target_uploads=1, source_channel_id="UC_TEST", max_source_to_try=2)

    assert seen[:2] == ["https://youtube.com/watch?v=a", "https://youtube.com/watch?v=b"]
