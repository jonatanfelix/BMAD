from pathlib import Path

from automation import worker_watchdog
from modules.utils import StateManager


def test_latest_activity_uses_err_log_and_job_files(tmp_path, monkeypatch):
    runtime_dir = tmp_path / "runtime"
    logs_dir = runtime_dir / "logs"
    job_dir = runtime_dir / "jobs" / "job_1"
    logs_dir.mkdir(parents=True)
    job_dir.mkdir(parents=True)

    out_log = logs_dir / "worker.log.out.log"
    err_log = logs_dir / "worker.log.err.log"
    state_file = job_dir / "state.json"
    job_log = job_dir / "job.log"

    out_log.write_text("out", encoding="utf-8")
    err_log.write_text("err", encoding="utf-8")
    state_file.write_text("{}", encoding="utf-8")
    job_log.write_text("job", encoding="utf-8")

    monkeypatch.setattr(worker_watchdog, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(worker_watchdog, "LOGS_DIR", logs_dir)
    monkeypatch.setattr(worker_watchdog, "WORKER_LOG", out_log)
    monkeypatch.setattr(worker_watchdog, "WORKER_ERR_LOG", err_log)

    out_mtime = 1_000
    err_mtime = 2_000
    state_mtime = 3_000
    job_mtime = 4_000
    for path, mtime in [
        (out_log, out_mtime),
        (err_log, err_mtime),
        (state_file, state_mtime),
        (job_log, job_mtime),
    ]:
        Path(path).touch()
        import os

        os.utime(path, (mtime, mtime))

    assert worker_watchdog._job_activity_mtime("job_1") == job_mtime
    assert worker_watchdog._latest_activity_mtime("job_1") == job_mtime


def test_job_activity_mtime_returns_zero_for_missing_job(tmp_path, monkeypatch):
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(parents=True)
    monkeypatch.setattr(worker_watchdog, "RUNTIME_DIR", runtime_dir)

    assert worker_watchdog._job_activity_mtime("missing") == 0.0


def test_stage_failure_does_not_force_terminal_job_status(tmp_path):
    job_dir = tmp_path / "job"
    job_dir.mkdir(parents=True)

    state_mgr = StateManager(job_dir)
    state_mgr.update_stage("DOWNLOAD", "DONE")
    state_mgr.update_stage("PRE_RENDER_QUALITY_1", "FAILED", {"score": 45})

    saved = state_mgr.load()
    assert saved["stages"]["PRE_RENDER_QUALITY_1"]["status"] == "FAILED"
    assert saved.get("status") == "PENDING"
