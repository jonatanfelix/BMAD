import json


def test_submit_rejects_non_whitelisted_channel(monkeypatch):
    import ui.app as app_module

    # Force config to contain allowed channels
    monkeypatch.setattr(
        app_module,
        "load_config",
        lambda: {"settings": {"source": {"allowed_channel_ids": ["ALLOWED"]}}},
    )

    class R:
        returncode = 0
        stderr = ""
        stdout = json.dumps({"duration": 4000, "channel_id": "NOT_ALLOWED", "title": "t"})

    monkeypatch.setattr(app_module.subprocess, "run", lambda *a, **k: R())
    monkeypatch.setattr(app_module, "job_store", type("JS", (), {"create_job": lambda *a, **k: {"id": "job_x"}})())

    c = app_module.app.test_client()
    r = c.post("/submit", json={"url": "https://youtube.com/watch?v=abc", "min_duration_sec": 1800})
    assert r.status_code == 400
    data = r.get_json()
    assert data["error"] == "channel_not_allowed"


def test_submit_accepts_whitelisted_channel(monkeypatch):
    import ui.app as app_module

    monkeypatch.setattr(
        app_module,
        "load_config",
        lambda: {"settings": {"source": {"allowed_channel_ids": ["ALLOWED"]}}},
    )

    class R:
        returncode = 0
        stderr = ""
        stdout = json.dumps({"duration": 4000, "channel_id": "ALLOWED", "title": "t"})

    monkeypatch.setattr(app_module.subprocess, "run", lambda *a, **k: R())
    monkeypatch.setattr(app_module, "job_store", type("JS", (), {"create_job": lambda *a, **k: {"id": "job_ok"}})())

    c = app_module.app.test_client()
    r = c.post("/submit", json={"url": "https://youtube.com/watch?v=abc", "min_duration_sec": 1800})
    assert r.status_code == 200
    data = r.get_json()
    assert data["job_id"] == "job_ok"
    assert data["status"] == "submitted"
