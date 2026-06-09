import json
from pathlib import Path


class _FakeDb:
    @staticmethod
    def get_daily_quota(date=None):
        return {"uploaded_count": 0, "target": 5}

    @staticmethod
    def list_pending_uploads(limit=1000):
        return []


def test_collect_runtime_snapshot_distinguishes_source_and_upload_queue(tmp_path):
    from modules import telegram_service

    runtime_dir = tmp_path / "runtime"
    jobs_dir = runtime_dir / "jobs" / "job_123"
    jobs_dir.mkdir(parents=True)
    (runtime_dir / "youtube").mkdir(parents=True)

    (runtime_dir / "queue.txt").write_text(
        "# Queue Inbox\nhttps://youtu.be/a\nhttps://youtu.be/b\n",
        encoding="utf-8",
    )
    (jobs_dir / "state.json").write_text(json.dumps({"status": "PENDING"}), encoding="utf-8")
    (jobs_dir / "job.log").write_text("processing", encoding="utf-8")
    (runtime_dir / "youtube" / "youtube_autotrigger_status.json").write_text(
        json.dumps({"state": "RUNNING_CYCLE"}),
        encoding="utf-8",
    )

    cfg = {
        "youtube": {"active_profile": "javier", "daily_quota_target": 5},
        "framing": {"require_approval": False},
    }

    snap = telegram_service._collect_runtime_snapshot(
        root_dir=tmp_path,
        config=cfg,
        db_module=_FakeDb,
    )

    assert snap["autopilot_state"] == "RUNNING_CYCLE"
    assert snap["source_queue"] == 2
    assert snap["pending_uploads"] == 0
    assert snap["active_job_id"] == "job_123"
    assert snap["approval_mode"] == "auto"


def test_build_status_message_explains_auto_approval_vs_source_queue():
    from modules import telegram_service

    text = telegram_service._build_status_message(
        {
            "autopilot_state": "RUNNING_CYCLE",
            "source_queue": 70,
            "pending_uploads": 0,
            "daily_uploaded": 0,
            "daily_target": 5,
            "approval_mode": "auto",
            "active_profile": "javier",
            "active_job_id": "job_abc",
            "active_job_status": "PENDING",
        }
    )

    assert "**Source Queue:** `70` item" in text
    assert "**Upload-Ready Queue:** `0` clip" in text
    assert "**Approval Mode:** `auto`" in text
    assert "Auto-approval aktif" in text
