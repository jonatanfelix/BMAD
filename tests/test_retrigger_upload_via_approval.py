import json


def test_approval_endpoint_allows_retrigger_when_already_approved(tmp_path, monkeypatch):
    import ui.app as app_module

    jobs_dir = tmp_path / "jobs"
    job_id = "job_r"
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    state = {
        "stages": {
            "APPROVAL": {
                "status": "APPROVED",
                "result": {"clips": [], "approved_list": [4]},
            }
        }
    }
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")

    monkeypatch.setattr(app_module, "JOBS_DIR", jobs_dir)

    called = {"popen": 0}

    import subprocess

    def fake_popen(cmd, cwd=None):
        called["popen"] += 1
        return None

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    client = app_module.app.test_client()
    r = client.post(
        f"/api/v1/jobs/{job_id}/approval",
        json={"approved_clips": [4]},
    )
    assert r.status_code == 200
    assert called["popen"] == 1
