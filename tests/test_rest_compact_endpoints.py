import json
from pathlib import Path


def _write_state_waiting(job_dir: Path):
    job_dir.mkdir(parents=True, exist_ok=True)
    state = {
        "stages": {
            "APPROVAL": {"status": "WAITING"}
        }
    }
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")


def test_status_compact_endpoint_limits_and_shapes(tmp_path, monkeypatch):
    # Import inside test so we can monkeypatch module-level paths
    import ui.app as app_module

    jobs_dir = tmp_path / "jobs"
    queue_file = tmp_path / "queue.txt"
    history_file = tmp_path / "history.txt"

    # Seed 3 pending jobs
    _write_state_waiting(jobs_dir / "job_A")
    _write_state_waiting(jobs_dir / "job_B")
    _write_state_waiting(jobs_dir / "job_C")

    # Seed queue with 3 urls
    queue_file.write_text(
        "# Queue\n"
        "https://example.com/1 # {\"provider\":\"x\"}\n"
        "https://example.com/2\n"
        "https://example.com/3\n",
        encoding="utf-8",
    )

    # Seed history
    history_file.write_text(
        "# History\n"
        + json.dumps({"job_id": "job_H1", "url": "https://example.com/h1", "status": "COMPLETED"})
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(app_module, "JOBS_DIR", jobs_dir)
    monkeypatch.setattr(app_module, "QUEUE_FILE", queue_file)
    monkeypatch.setattr(app_module, "HISTORY_FILE", history_file)

    client = app_module.app.test_client()

    # RED (expected to fail until endpoint exists)
    r = client.get("/api/status_compact?pending_limit=2&queue_limit=2")
    assert r.status_code == 200

    data = r.get_json()
    assert set(data.keys()) == {"pending", "queue", "running_count"}

    assert isinstance(data["pending"], list)
    assert len(data["pending"]) == 2
    assert set(data["pending"][0].keys()) == {"job_id", "status"}

    assert isinstance(data["queue"], list)
    assert len(data["queue"]) == 2
    assert set(data["queue"][0].keys()) == {"url"}

    assert isinstance(data["running_count"], int)


def test_status_compact_defaults_are_capped(tmp_path, monkeypatch):
    import ui.app as app_module

    jobs_dir = tmp_path / "jobs"
    queue_file = tmp_path / "queue.txt"

    # Seed many pending jobs (more than default cap)
    for i in range(60):
        _write_state_waiting(jobs_dir / f"job_{i:03d}")

    # Seed many queue urls (more than default cap)
    lines = ["# Queue\n"]
    for i in range(60):
        lines.append(f"https://example.com/{i}\n")
    queue_file.write_text("".join(lines), encoding="utf-8")

    monkeypatch.setattr(app_module, "JOBS_DIR", jobs_dir)
    monkeypatch.setattr(app_module, "QUEUE_FILE", queue_file)

    client = app_module.app.test_client()

    # No params: should still cap (not unlimited)
    r = client.get("/api/status_compact")
    assert r.status_code == 200
    data = r.get_json()
    assert len(data["pending"]) == 50
    assert len(data["queue"]) == 50


def test_status_compact_pending_order_is_deterministic(tmp_path, monkeypatch):
    import ui.app as app_module

    jobs_dir = tmp_path / "jobs"
    queue_file = tmp_path / "queue.txt"
    queue_file.write_text("# Queue\n", encoding="utf-8")

    _write_state_waiting(jobs_dir / "job_B")
    _write_state_waiting(jobs_dir / "job_A")
    _write_state_waiting(jobs_dir / "job_C")

    monkeypatch.setattr(app_module, "JOBS_DIR", jobs_dir)
    monkeypatch.setattr(app_module, "QUEUE_FILE", queue_file)

    client = app_module.app.test_client()
    r = client.get("/api/status_compact?pending_limit=2&queue_limit=1")
    assert r.status_code == 200
    data = r.get_json()
    assert [p["job_id"] for p in data["pending"]] == ["job_A", "job_B"]


def test_history_compact_endpoint_returns_urls(tmp_path, monkeypatch):
    import ui.app as app_module

    history_file = tmp_path / "history.txt"
    history_file.write_text(
        "# History\n"
        + "\n".join(
            [
                json.dumps({"job_id": "job_1", "url": "https://example.com/a", "status": "COMPLETED"}),
                json.dumps({"job_id": "job_2", "url": "https://example.com/b", "status": "COMPLETED"}),
                "",
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(app_module, "HISTORY_FILE", history_file)

    client = app_module.app.test_client()

    # RED (expected to fail until endpoint exists)
    r = client.get("/api/history_compact?limit=1")
    assert r.status_code == 200
    data = r.get_json()
    assert set(data.keys()) == {"urls"}
    assert data["urls"] == ["https://example.com/b"]
