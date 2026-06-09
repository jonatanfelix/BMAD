from datetime import datetime
from zoneinfo import ZoneInfo


def test_schedule_allows_first_immediate_upload_when_enabled():
    from bmad_mcp.tools.upload import _schedule_window_check

    cfg = {
        "enabled": True,
        "timezone": "Asia/Jakarta",
        "mode": "formula",
        "first_slot_time": "08:37",
        "interval_min": 144,
        "slots_count": 5,
        "window_before_min": 15,
        "window_after_min": 15,
        "first_window_backward_disabled": True,
        "allow_first_immediate_if_empty": True,
    }

    result = _schedule_window_check(
        cfg,
        uploaded_count=0,
        now_dt=datetime(2026, 3, 7, 7, 0, 0, tzinfo=ZoneInfo("Asia/Jakarta")),
    )

    assert result["allowed"] is True
    assert result["status"] == "SCHEDULE_FIRST_IMMEDIATE"


def test_schedule_blocks_before_first_slot_when_immediate_disabled():
    from bmad_mcp.tools.upload import _schedule_window_check

    cfg = {
        "enabled": True,
        "timezone": "Asia/Jakarta",
        "mode": "formula",
        "first_slot_time": "08:37",
        "interval_min": 144,
        "slots_count": 5,
        "window_before_min": 15,
        "window_after_min": 15,
        "first_window_backward_disabled": True,
        "allow_first_immediate_if_empty": False,
    }

    result = _schedule_window_check(
        cfg,
        uploaded_count=0,
        now_dt=datetime(2026, 3, 7, 7, 0, 0, tzinfo=ZoneInfo("Asia/Jakarta")),
    )

    assert result["allowed"] is False
    assert result["status"] == "SCHEDULE_WINDOW_CLOSED"


def test_schedule_allows_immediate_until_daily_target_when_enabled():
    from bmad_mcp.tools.upload import _schedule_window_check

    cfg = {
        "enabled": True,
        "timezone": "Asia/Jakarta",
        "mode": "formula",
        "first_slot_time": "08:37",
        "interval_min": 144,
        "slots_count": 5,
        "window_before_min": 15,
        "window_after_min": 15,
        "first_window_backward_disabled": True,
        "allow_first_immediate_if_empty": False,
        "allow_immediate_until_target": True,
    }

    result = _schedule_window_check(
        cfg,
        uploaded_count=1,
        daily_target=5,
        now_dt=datetime(2026, 3, 7, 9, 0, 0, tzinfo=ZoneInfo("Asia/Jakarta")),
    )

    assert result["allowed"] is True
    assert result["status"] == "SCHEDULE_UNTIL_TARGET_IMMEDIATE"
