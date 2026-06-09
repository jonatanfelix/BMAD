import json


def test_runner_quota_respects_config_target(tmp_path, monkeypatch):
    import runner as runner_module
    import bmad_mcp.db as mcp_db

    # Make DB say target=5, but config requests daily_quota_target=2
    monkeypatch.setattr(mcp_db, "get_daily_quota", lambda date=None: {"uploaded_count": 2, "target": 5})
    monkeypatch.setattr(mcp_db, "set_daily_quota_target", lambda target, date=None: None)

    job_id = "job_q"
    job_dir = tmp_path / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    state = {
        "stages": {
            "APPROVAL": {
                "status": "APPROVED",
                "result": {"clips": [{"clip_idx": 1, "path": str(job_dir / "output_vertical_1.mp4"), "moment": {"transcript": "t"}}]},
            }
        }
    }
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")

    cfg = {
        "paths": {"output_dir": str(tmp_path)},
        "youtube": {"enabled": True, "daily_quota_target": 2},
    }

    res = runner_module.upload_approved_clips(job_id, cfg)
    assert res == []
    saved = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
    assert saved["stages"]["UPLOAD"]["status"] == "QUEUED"
