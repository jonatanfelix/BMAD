def test_cooldown_is_based_on_success_only(monkeypatch):
    from bmad_mcp import db

    # No uploads yet
    monkeypatch.setattr(db, "get_last_successful_upload_at", lambda: None)
    r = db.is_upload_cooldown_active(7200)
    assert r["active"] is False
