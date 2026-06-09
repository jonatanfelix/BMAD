import json
from pathlib import Path


def _write_config(root: Path) -> None:
    cfg = root / "config" / "app_config.yaml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(
        """
youtube:
  daily_quota_target: 5
  privacy_status: public
settings:
  youtube_autotrigger:
    enabled: true
    interval_sec: 45
    heartbeat_ttl_sec: 180
""".strip()
        + "\n",
        encoding="utf-8",
    )


def test_run_once_writes_status_heartbeat(monkeypatch, tmp_path):
    from modules.youtube_autotrigger import YouTubeAutotrigger

    _write_config(tmp_path)

    monkeypatch.setattr(
        "modules.youtube_autotrigger.bmad_daily_quota_run",
        lambda **kwargs: {
            "target": 5,
            "uploaded": 2,
            "jobs_submitted": 0,
            "tried_sources": 0,
        },
    )
    monkeypatch.setattr(
        "modules.youtube_autotrigger.run_selection_feedback_cycle",
        lambda **kwargs: {"processed_uploads": 1, "collected": 1, "classified": 1, "recommendations": 0},
    )

    runner = YouTubeAutotrigger(bmad_root=tmp_path)
    runner.run_once()

    status = json.loads(runner.status_file.read_text(encoding="utf-8"))
    assert status["state"] == "IDLE"
    assert status["pid"] > 0
    assert status["interval_sec"] == 45
    assert status["last_heartbeat_at"]
    assert status["last_cycle_started_at"]
    assert status["last_cycle_finished_at"]
    assert status["last_result"]["uploaded"] == 2
    assert status["last_result"]["selection_feedback"]["processed_uploads"] == 1


def test_ensure_autotrigger_running_starts_subprocess_when_missing(monkeypatch, tmp_path):
    from modules import youtube_autotrigger as mod

    _write_config(tmp_path)
    launches = []

    class DummyProc:
        pid = 43210

    def fake_popen(args, **kwargs):
        launches.append({"args": args, "kwargs": kwargs})
        return DummyProc()

    monkeypatch.setattr(mod, "_is_pid_running", lambda pid: False)
    monkeypatch.setattr(mod.subprocess, "Popen", fake_popen)

    result = mod.ensure_autotrigger_running(bmad_root=tmp_path)

    assert result["started"] is True
    assert launches
    assert any("youtube_autotrigger.py" in str(part) for part in launches[0]["args"])


def test_ensure_autotrigger_running_skips_when_process_is_healthy(monkeypatch, tmp_path):
    from modules import youtube_autotrigger as mod

    _write_config(tmp_path)
    runner = mod.YouTubeAutotrigger(bmad_root=tmp_path)
    runner.pid_file.parent.mkdir(parents=True, exist_ok=True)
    runner.pid_file.write_text(json.dumps({"pid": 999, "started_at": "2026-03-06T10:00:00"}), encoding="utf-8")
    runner.status_file.write_text(json.dumps({"pid": 999, "state": "RUNNING", "last_heartbeat_at": "2026-03-06T10:02:00"}), encoding="utf-8")

    monkeypatch.setattr(mod, "_is_pid_running", lambda pid: True)
    monkeypatch.setattr(mod, "_pid_matches_autotrigger", lambda pid, expected_script=None: True)
    monkeypatch.setattr(mod, "_now", lambda: __import__("datetime").datetime.fromisoformat("2026-03-06T10:02:30"))

    called = {"value": False}

    def fake_popen(*args, **kwargs):
        called["value"] = True
        raise AssertionError("should not launch a new autotrigger")

    monkeypatch.setattr(mod.subprocess, "Popen", fake_popen)

    result = mod.ensure_autotrigger_running(bmad_root=tmp_path)

    assert result["started"] is False
    assert result["status"] == "already_running"
    assert called["value"] is False


def test_ensure_autotrigger_running_does_not_overwrite_live_status(monkeypatch, tmp_path):
    from modules import youtube_autotrigger as mod

    _write_config(tmp_path)
    runner = mod.YouTubeAutotrigger(bmad_root=tmp_path)
    runner.pid_file.parent.mkdir(parents=True, exist_ok=True)
    runner.pid_file.write_text(json.dumps({"pid": 999, "started_at": "2026-03-06T10:00:00"}), encoding="utf-8")
    runner.status_file.write_text(json.dumps({"pid": 999, "state": "RUNNING", "last_heartbeat_at": "2026-03-06T10:01:00"}), encoding="utf-8")

    monkeypatch.setattr(mod, "_is_pid_running", lambda pid: True)
    monkeypatch.setattr(mod, "_pid_matches_autotrigger", lambda pid, expected_script=None: True)
    monkeypatch.setattr(mod, "_now", lambda: __import__("datetime").datetime.fromisoformat("2026-03-06T10:02:00"))

    result = mod.ensure_autotrigger_running(bmad_root=tmp_path)

    saved = json.loads(runner.status_file.read_text(encoding="utf-8"))
    assert result["status"] == "already_running"
    assert saved["pid"] == 999


def test_is_pid_running_falls_back_to_tasklist(monkeypatch):
    from modules import youtube_autotrigger as mod

    def fake_kill(pid, sig):
        raise PermissionError("windows pid probe failed")

    class DummyResult:
        stdout = "python.exe                 999 Console                    1     10,000 K"
        stderr = ""

    monkeypatch.setattr(mod.os, "kill", fake_kill)
    monkeypatch.setattr(mod.subprocess, "run", lambda *args, **kwargs: DummyResult())

    assert mod._is_pid_running(999) is True


def test_ensure_autotrigger_running_restarts_stale_worker(monkeypatch, tmp_path):
    from modules import youtube_autotrigger as mod

    _write_config(tmp_path)
    runner = mod.YouTubeAutotrigger(bmad_root=tmp_path)
    runner.pid_file.parent.mkdir(parents=True, exist_ok=True)
    runner.pid_file.write_text(json.dumps({"pid": 999, "started_at": "2026-03-06T10:00:00"}), encoding="utf-8")
    runner.status_file.write_text(json.dumps({"pid": 999, "state": "RUNNING", "last_heartbeat_at": "2026-03-06T10:00:00"}), encoding="utf-8")

    class DummyProc:
        pid = 43210

    launches = []
    terminated = []

    monkeypatch.setattr(mod, "_is_pid_running", lambda pid: True)
    monkeypatch.setattr(mod, "_pid_matches_autotrigger", lambda pid, expected_script=None: True)
    monkeypatch.setattr(mod, "_now", lambda: __import__("datetime").datetime.fromisoformat("2026-03-06T10:10:00"))
    monkeypatch.setattr(mod, "_terminate_pid", lambda pid: terminated.append(pid) or True)
    monkeypatch.setattr(mod.subprocess, "Popen", lambda *args, **kwargs: launches.append((args, kwargs)) or DummyProc())

    result = mod.ensure_autotrigger_running(bmad_root=tmp_path)

    assert result["started"] is True
    assert terminated == [999]
    assert launches


def test_ensure_single_instance_recovers_stale_lock(monkeypatch, tmp_path):
    from modules.youtube_autotrigger import YouTubeAutotrigger

    _write_config(tmp_path)
    runner = YouTubeAutotrigger(bmad_root=tmp_path)
    runner.instance_lock_file.parent.mkdir(parents=True, exist_ok=True)
    runner.instance_lock_file.write_text("stale", encoding="utf-8")

    monkeypatch.setattr("modules.youtube_autotrigger._is_pid_running", lambda pid: False)
    monkeypatch.setattr("modules.youtube_autotrigger._pid_matches_autotrigger", lambda pid, expected_script=None: False)

    assert runner._ensure_single_instance() is True
    assert runner.instance_lock_file.exists()


def test_write_status_resets_stale_fields_when_pid_changes(monkeypatch, tmp_path):
    from modules.youtube_autotrigger import YouTubeAutotrigger

    _write_config(tmp_path)
    runner = YouTubeAutotrigger(bmad_root=tmp_path)
    runner.status_file.parent.mkdir(parents=True, exist_ok=True)
    runner.status_file.write_text(
        json.dumps(
            {
                "pid": 999,
                "started_at": "2026-03-06T10:00:00",
                "launched_pid": 888,
                "existing_pid": 777,
                "launcher": "old",
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr("modules.youtube_autotrigger.os.getpid", lambda: 123)
    monkeypatch.setattr("modules.youtube_autotrigger._now", lambda: __import__("datetime").datetime.fromisoformat("2026-03-06T10:05:00"))

    runner._write_status("STARTING")
    saved = json.loads(runner.status_file.read_text(encoding="utf-8"))

    assert saved["pid"] == 123
    assert saved["started_at"] == "2026-03-06T10:05:00"
    assert "launched_pid" not in saved
    assert "existing_pid" not in saved
    assert "launcher" not in saved


def test_main_uses_config_interval_when_flag_is_omitted(monkeypatch):
    from modules import youtube_autotrigger as mod

    captured = {}

    class DummyRunner:
        def __init__(self, *args, **kwargs):
            pass

        def _ensure_single_instance(self):
            return True

        def _cleanup_pid(self):
            return None

        def run_once(self):
            return None

        def run_forever(self, interval_sec=None):
            captured["interval_sec"] = interval_sec
            return 0

    monkeypatch.setattr(mod, "YouTubeAutotrigger", DummyRunner)

    assert mod.main([]) == 0
    assert captured["interval_sec"] is None
