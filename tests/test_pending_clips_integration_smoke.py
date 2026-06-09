import json
import os
import shutil
from pathlib import Path

import pytest


def test_pending_clips_snapshot_smoke(monkeypatch, tmp_path):
    if str(os.environ.get("BMAD_RUN_INTEGRATION", "")).lower() not in ("1", "true", "yes"):
        pytest.skip("Integration test disabled (set BMAD_RUN_INTEGRATION=1 to run)")

    import ui.app as app_module

    fixture_dir = Path(__file__).parent / "fixtures" / "openclaw_pending_snapshot"
    job_id = "job_snapshot"
    jobs_dir = tmp_path / "jobs"
    job_dir = jobs_dir / job_id
    shutil.copytree(fixture_dir, job_dir)

    monkeypatch.setattr(app_module, "JOBS_DIR", jobs_dir)
    client = app_module.app.test_client()

    r = client.get(f"/api/v1/jobs/{job_id}/clips/pending")
    assert r.status_code == 200
    data = r.get_json()
    assert data["job_id"] == job_id
    assert isinstance(data.get("clips"), list) and len(data["clips"]) == 1

    clip = data["clips"][0]
    required = {
        "clip_idx",
        "path",
        "transcript",
        "upload_gate",
        "hook_text_candidate",
        "hook_source_candidate",
        "llm_hook_score",
        "llm_verdict",
        "llm_signals",
        "candidate_title",
        "niche",
        "hook_overlay_meta",
        "hook_overlay_meta_pending",
        "hook_overlay_meta_status",
    }
    assert required.issubset(set(clip.keys()))
    assert clip["llm_verdict"] == "strong"
    assert clip["llm_signals"] == ["curiosity_gap", "specificity"]
    assert clip["candidate_title"]
    assert clip["hook_overlay_meta_status"] == "AVAILABLE"
    assert isinstance(clip["hook_overlay_meta"], dict)
