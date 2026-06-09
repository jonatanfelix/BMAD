def test_daily_quota_run_marks_source_hold_when_model_rejects_fresh_clip(monkeypatch):
    from bmad_mcp.tools import orchestration

    updates = []

    monkeypatch.setattr(orchestration.db, "acquire_lock", lambda *args, **kwargs: True)
    monkeypatch.setattr(orchestration.db, "release_lock", lambda *args, **kwargs: None)
    monkeypatch.setattr(orchestration.db, "get_daily_quota", lambda date=None: {"uploaded_count": 0, "target": 5})
    monkeypatch.setattr(orchestration, "_drain_pending_uploads", lambda max_uploads, upload_privacy: {"tried": 0, "uploaded": 0, "deferred": 0, "held": 0, "failed": 0, "items": []})
    monkeypatch.setattr(orchestration, "yt_list_new_uploads", lambda *args, **kwargs: {"items": []})
    monkeypatch.setattr(orchestration, "bmad_register_sources", lambda *args, **kwargs: None)
    monkeypatch.setattr(orchestration.db, "get_unprocessed_sources", lambda limit=20: [{"source_id": "src1", "url": "https://youtube.com/watch?v=x", "attempts": 0}])
    monkeypatch.setattr(orchestration, "bmad_submit_job", lambda url: {"job_id": "job_x"})
    monkeypatch.setattr(orchestration.db, "update_source_status", lambda source_id, status, reason=None: updates.append(("source", source_id, status, reason)))
    monkeypatch.setattr(orchestration.db, "update_job_status", lambda job_id, status, reason=None: updates.append(("job", job_id, status, reason)))
    monkeypatch.setattr(orchestration.db, "update_upload_status", lambda job_id, clip_no, status: updates.append(("upload", job_id, clip_no, status)))
    monkeypatch.setattr(orchestration, "bmad_wait_for_job", lambda job_id, timeout_sec=3600: {"final_state": "DONE"})
    monkeypatch.setattr(orchestration, "bmad_evaluate_clarity", lambda job_id: {"overall": {"decision": "KEEP"}, "clips": [{"clip_no": 1, "decision": "KEEP", "suggested_title": "weak"}]})
    monkeypatch.setattr(orchestration, "bmad_upload_clip_to_youtube", lambda **kwargs: {"status": "HOLD_REQUIRED", "error": "Model reviewer rejected all variants"})
    monkeypatch.setattr(orchestration.db, "enqueue_upload", lambda *args, **kwargs: None)

    result = orchestration.bmad_daily_quota_run(target_uploads=1, source_channel_id="channel_x")

    assert result["results"][0]["decision"] == "HOLD"
    assert any(row == ("job", "job_x", "COMPLETED", "HOLD") for row in updates)
    assert any(row == ("source", "src1", "PROCESSED", "Hold for metadata review") for row in updates)
