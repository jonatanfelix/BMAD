def test_daily_upload_budget_counts_pending_ready_inventory(monkeypatch):
    import runner as runner_module
    import bmad_mcp.db as mcp_db

    monkeypatch.setattr(mcp_db, "get_daily_quota", lambda date=None: {"uploaded_count": 2, "target": 5})
    monkeypatch.setattr(mcp_db, "list_pending_uploads", lambda limit=1000: [{"job_id": "a"}, {"job_id": "b"}])

    budget = runner_module._daily_upload_budget({"youtube": {"daily_quota_target": 5}})

    assert budget["target"] == 5
    assert budget["uploaded"] == 2
    assert budget["pending"] == 2
    assert budget["remaining"] == 1


def test_should_stop_multiclip_processing_when_ready_count_hits_remaining_budget():
    import runner as runner_module

    budget = {"remaining": 1}

    assert runner_module._should_stop_multiclip_processing(ready_count=1, budget=budget) is True
    assert runner_module._should_stop_multiclip_processing(ready_count=0, budget=budget) is False
