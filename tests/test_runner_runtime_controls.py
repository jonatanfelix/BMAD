def test_refresh_live_runtime_controls_updates_youtube_section(monkeypatch):
    import runner

    current = {
        "youtube": {
            "enabled": True,
            "upload_schedule": {"allow_immediate_until_target": True},
        },
        "settings": {"moment_selection": {"enabled": True}},
    }

    monkeypatch.setattr(
        runner,
        "load_config",
        lambda: {
            "youtube": {
                "enabled": False,
                "upload_schedule": {"allow_immediate_until_target": False},
            }
        },
    )

    refreshed = runner._refresh_live_runtime_controls(current)

    assert refreshed["youtube"]["enabled"] is False
    assert refreshed["youtube"]["upload_schedule"]["allow_immediate_until_target"] is False
    assert refreshed["settings"]["moment_selection"]["enabled"] is True


def test_get_upload_blocker_state_returns_quota_lock_reason():
    import runner

    class FakeDb:
        def get_lock(self, key):
            if key == "yt_quota_exceeded":
                return {"key": key, "owner": "quotaExceeded"}
            return None

    blocker = runner._get_upload_blocker_state(FakeDb())

    assert blocker["status"] == "QUOTA_REACHED"
    assert "quota" in blocker["reason"].lower()


def test_get_upload_blocker_state_returns_none_without_locks():
    import runner

    class FakeDb:
        def get_lock(self, key):
            return None

    assert runner._get_upload_blocker_state(FakeDb()) is None


def test_get_queue_pause_reason_returns_schedule_reason():
    import runner

    class FakeDb:
        def get_lock(self, key):
            return None

        def get_daily_quota(self):
            return {"uploaded_count": 0, "target": 5}

    cfg = {
        "youtube": {
            "enabled": True,
            "daily_quota_target": 5,
            "upload_schedule": {"enabled": True},
        }
    }

    reason = runner._get_queue_pause_reason(
        cfg,
        FakeDb(),
        schedule_checker=lambda schedule_cfg, uploaded_count, daily_target: {
            "allowed": False,
            "reason": "Outside upload window",
        },
    )

    assert reason == "Outside upload window"


def test_get_queue_pause_reason_prefers_upload_blocker_lock():
    import runner

    class FakeDb:
        def get_lock(self, key):
            if key == "yt_quota_exceeded":
                return {"key": key, "owner": "quotaExceeded"}
            return None

        def get_daily_quota(self):
            raise AssertionError("quota should not be read when a blocker lock exists")

    cfg = {"youtube": {"enabled": True}}

    reason = runner._get_queue_pause_reason(cfg, FakeDb())

    assert "quota" in reason.lower()
