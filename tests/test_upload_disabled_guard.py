import json


def test_runner_upload_approved_skips_when_upload_disabled(tmp_path, monkeypatch):
    import runner as runner_module

    job_id = "job_x"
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
        "youtube": {"enabled": False},
    }

    res = runner_module.upload_approved_clips(job_id, cfg)
    assert res == []

    # state.json should contain UPLOAD stage with QUEUED because clips are deferred
    saved = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
    assert saved["stages"]["UPLOAD"]["status"] == "QUEUED"


def test_upload_tool_blocks_when_upload_disabled(monkeypatch, tmp_path):
    from bmad_mcp.tools import upload as upload_tool

    # Ensure idempotency doesn't short-circuit
    monkeypatch.setattr(upload_tool.db, "check_upload_exists", lambda job_id, clip_no: None)
    monkeypatch.setattr(upload_tool.db, "get_daily_quota", lambda date=None: {"uploaded_count": 0, "target": 5})

    job_id = "job_y"
    jd = tmp_path / job_id
    jd.mkdir(parents=True, exist_ok=True)
    (jd / "output_vertical_1.mp4").write_bytes(b"fake")
    monkeypatch.setattr(upload_tool, "JOBS_DIR", tmp_path)

    # Monkeypatch yaml load to simulate youtube.enabled false
    monkeypatch.setattr(upload_tool.yaml, "safe_load", lambda _: {"youtube": {"enabled": False}})

    res = upload_tool.bmad_upload_clip_to_youtube(
        job_id=job_id,
        clip_no=1,
        title="t",
        description="d",
        tags=[],
        privacy="private",
    )
    assert res["status"] == "UPLOAD_DISABLED"
