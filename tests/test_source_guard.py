import json


def test_source_guard_rejects_non_whitelisted_channel(tmp_path, monkeypatch):
    from modules import source_guard

    (tmp_path / "input.mp4").write_bytes(b"x")
    (tmp_path / "info.json").write_text(
        json.dumps({"channel_id": "NOT_ALLOWED", "duration": 4000}),
        encoding="utf-8",
    )

    monkeypatch.setattr(source_guard, "probe_video_height", lambda p: 1080)

    cfg = {"settings": {"source": {"allowed_channel_ids": ["A", "B"]}, "download": {"min_height": 720}}}
    ok, reason = source_guard.validate_source(tmp_path, cfg)
    assert ok is False
    assert reason == "channel_not_allowed"


def test_source_guard_rejects_low_res(tmp_path, monkeypatch):
    from modules import source_guard

    (tmp_path / "input.mp4").write_bytes(b"x")
    (tmp_path / "info.json").write_text(
        json.dumps({"channel_id": "A", "duration": 4000}),
        encoding="utf-8",
    )

    monkeypatch.setattr(source_guard, "probe_video_height", lambda p: 144)

    cfg = {
        "settings": {
            "source": {"allowed_channel_ids": ["A"], "min_duration_sec": 1800},
            "download": {"min_height": 720},
        }
    }
    ok, reason = source_guard.validate_source(tmp_path, cfg)
    assert ok is False
    assert reason == "source_too_low_res"


def test_source_guard_rejects_short_duration(tmp_path, monkeypatch):
    from modules import source_guard

    (tmp_path / "input.mp4").write_bytes(b"x")
    (tmp_path / "info.json").write_text(
        json.dumps({"channel_id": "A", "duration": 100}),
        encoding="utf-8",
    )

    monkeypatch.setattr(source_guard, "probe_video_height", lambda p: 1080)

    cfg = {
        "settings": {
            "source": {"allowed_channel_ids": ["A"], "min_duration_sec": 1800},
            "download": {"min_height": 720},
        }
    }
    ok, reason = source_guard.validate_source(tmp_path, cfg)
    assert ok is False
    assert reason == "duration_too_short"


def test_source_guard_allows_when_all_checks_pass(tmp_path, monkeypatch):
    from modules import source_guard

    (tmp_path / "input.mp4").write_bytes(b"x")
    (tmp_path / "info.json").write_text(
        json.dumps({"channel_id": "A", "duration": 4000}),
        encoding="utf-8",
    )

    monkeypatch.setattr(source_guard, "probe_video_height", lambda p: 1080)

    cfg = {
        "settings": {
            "source": {"allowed_channel_ids": ["A"], "min_duration_sec": 1800},
            "download": {"min_height": 720},
        }
    }
    ok, reason = source_guard.validate_source(tmp_path, cfg)
    assert ok is True
    assert reason == "ok"
