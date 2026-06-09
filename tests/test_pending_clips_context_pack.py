import json
from pathlib import Path


REQUIRED_FIELDS = {
    "clip_idx",
    "path",
    "transcript",
    "upload_gate",
    "pre_context",
    "post_context",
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


def test_pending_clips_endpoint_includes_pre_post_context(tmp_path, monkeypatch):
    import ui.app as app_module

    jobs_dir = tmp_path / "jobs"
    job_id = "job_ctx"
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    # Seed APPROVAL.WAITING state with one clip
    state = {
        "stages": {
            "APPROVAL": {
                "status": "WAITING",
                "result": {
                    "clips": [
                        {
                            "clip_idx": 1,
                            "path": str(job_dir / "clip_1.mp4"),
                            "moment": {"transcript": "isi klip"},
                        }
                    ]
                },
            }
        }
    }
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")

    # Seed text pack with context fields
    text_pack = {
        "job_id": job_id,
        "language": "id",
        "clips": [
            {
                "clip_no": 1,
                "pre_context": "sebelum klip",
                "transcript": "isi klip",
                "post_context": "sesudah klip",
            }
        ],
    }
    (job_dir / "clip_text_pack.json").write_text(json.dumps(text_pack), encoding="utf-8")

    monkeypatch.setattr(app_module, "JOBS_DIR", jobs_dir)

    client = app_module.app.test_client()
    r = client.get(f"/api/v1/jobs/{job_id}/clips/pending")
    assert r.status_code == 200
    data = r.get_json()
    assert data["job_id"] == job_id
    assert len(data["clips"]) == 1

    clip = data["clips"][0]
    assert REQUIRED_FIELDS.issubset(set(clip.keys()))
    assert clip["clip_idx"] == 1
    assert clip["pre_context"] == "sebelum klip"
    assert clip["post_context"] == "sesudah klip"
    assert clip["hook_overlay_meta"] is None
    assert clip["hook_overlay_meta_pending"] is True
    assert clip["hook_overlay_meta_status"] == "PENDING"


def test_pending_clips_context_is_capped(tmp_path, monkeypatch):
    import ui.app as app_module

    jobs_dir = tmp_path / "jobs"
    job_id = "job_ctx2"
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    state = {
        "stages": {
            "APPROVAL": {
                "status": "WAITING",
                "result": {"clips": [{"clip_idx": 1, "path": str(job_dir / "clip_1.mp4"), "moment": {"transcript": "isi"}}]},
            }
        }
    }
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")

    long_text = "x" * 5000
    text_pack = {
        "job_id": job_id,
        "language": "id",
        "clips": [{"clip_no": 1, "pre_context": long_text, "transcript": "isi", "post_context": long_text}],
    }
    (job_dir / "clip_text_pack.json").write_text(json.dumps(text_pack), encoding="utf-8")

    monkeypatch.setattr(app_module, "JOBS_DIR", jobs_dir)

    client = app_module.app.test_client()
    r = client.get(f"/api/v1/jobs/{job_id}/clips/pending")
    assert r.status_code == 200
    data = r.get_json()
    clip = data["clips"][0]
    assert REQUIRED_FIELDS.issubset(set(clip.keys()))
    assert len(clip["pre_context"]) == 800
    assert len(clip["post_context"]) == 800
    assert clip["hook_overlay_meta"] is None
    assert clip["hook_overlay_meta_pending"] is True
    assert clip["hook_overlay_meta_status"] == "PENDING"


def test_pending_clips_exposes_hook_metadata_chain(tmp_path, monkeypatch):
    import ui.app as app_module

    jobs_dir = tmp_path / "jobs"
    job_id = "job_hook_meta"
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    state = {
        "stages": {
            "APPROVAL": {
                "status": "WAITING",
                "result": {
                    "clips": [
                        {
                            "clip_idx": 1,
                            "path": str(job_dir / "clip_1.mp4"),
                            "moment": {
                                "transcript": "isi klip",
                                "hook_text": "Gue nggak nyangka bisa segini!",
                                "hook_source": "llm_scorer",
                                "llm_hook_score": 8.7,
                                "llm_verdict": "strong",
                                "llm_signals": ["curiosity_gap", "specificity"],
                                "candidate_title": "Gue nggak nyangka bisa segini",
                                "niche": "finance",
                            },
                        }
                    ]
                },
            },
            "SUBTITLE_1": {
                "status": "DONE",
                "result": {
                    "hook_overlay_meta": {
                        "source": "llm_hint",
                        "hook_text": "Gue nggak nyangka bisa segini!",
                        "hook_density_score": 0.83,
                        "hook_phrase_start": 1.2,
                        "hook_phrase_end": 2.0,
                        "overlay_display_start": 0.5,
                        "overlay_display_end": 3.0,
                        "hint_alignment_score": 1.0,
                    }
                },
            },
        }
    }
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")

    monkeypatch.setattr(app_module, "JOBS_DIR", jobs_dir)
    client = app_module.app.test_client()
    r = client.get(f"/api/v1/jobs/{job_id}/clips/pending")
    assert r.status_code == 200
    data = r.get_json()
    clip = data["clips"][0]

    assert REQUIRED_FIELDS.issubset(set(clip.keys()))
    assert clip["hook_text_candidate"] == "Gue nggak nyangka bisa segini!"
    assert clip["hook_source_candidate"] == "llm_scorer"
    assert clip["llm_hook_score"] == 8.7
    assert clip["llm_verdict"] == "strong"
    assert clip["llm_signals"] == ["curiosity_gap", "specificity"]
    assert clip["candidate_title"] == "Gue nggak nyangka bisa segini"
    assert clip["niche"] == "finance"
    assert clip["hook_overlay_meta"]["source"] == "llm_hint"
    assert clip["hook_overlay_meta"]["hint_alignment_score"] == 1.0
    assert clip["hook_overlay_meta_pending"] is False
    assert clip["hook_overlay_meta_status"] == "AVAILABLE"


def test_pending_clips_hook_overlay_unavailable_when_subtitle_done_without_meta(tmp_path, monkeypatch):
    import ui.app as app_module

    jobs_dir = tmp_path / "jobs"
    job_id = "job_hook_unavailable"
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    state = {
        "stages": {
            "APPROVAL": {
                "status": "WAITING",
                "result": {
                    "clips": [
                        {
                            "clip_idx": 1,
                            "path": str(job_dir / "clip_1.mp4"),
                            "moment": {"transcript": "isi klip"},
                        }
                    ]
                },
            },
            "SUBTITLE_1": {
                "status": "DONE",
                "result": {},
            },
        }
    }
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")

    monkeypatch.setattr(app_module, "JOBS_DIR", jobs_dir)
    client = app_module.app.test_client()
    r = client.get(f"/api/v1/jobs/{job_id}/clips/pending")
    assert r.status_code == 200
    clip = r.get_json()["clips"][0]

    assert REQUIRED_FIELDS.issubset(set(clip.keys()))
    assert clip["hook_overlay_meta"] is None
    assert clip["hook_overlay_meta_pending"] is False
    assert clip["hook_overlay_meta_status"] == "UNAVAILABLE"


def test_pending_clips_exposes_hook_divergence_candidate_vs_overlay_source(tmp_path, monkeypatch):
    import ui.app as app_module

    jobs_dir = tmp_path / "jobs"
    job_id = "job_hook_divergence"
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    state = {
        "stages": {
            "APPROVAL": {
                "status": "WAITING",
                "result": {
                    "clips": [
                        {
                            "clip_idx": 1,
                            "path": str(job_dir / "clip_1.mp4"),
                            "moment": {
                                "transcript": "isi klip",
                                "hook_text": "hint dari llm",
                                "hook_source": "llm_scorer",
                                "llm_signals": {"curiosity_gap": 0.8, "noise": 0.0},
                            },
                        }
                    ]
                },
            },
            "SUBTITLE_1": {
                "status": "DONE",
                "result": {
                    "hook_overlay_meta": {
                        "source": "density",
                        "hook_text": "hasil density",
                        "hint_alignment_score": 0.0,
                    }
                },
            },
        }
    }
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")

    monkeypatch.setattr(app_module, "JOBS_DIR", jobs_dir)
    client = app_module.app.test_client()
    r = client.get(f"/api/v1/jobs/{job_id}/clips/pending")
    assert r.status_code == 200
    clip = r.get_json()["clips"][0]

    assert REQUIRED_FIELDS.issubset(set(clip.keys()))
    assert clip["hook_source_candidate"] == "llm_scorer"
    assert clip["hook_overlay_meta"]["source"] == "density"
    assert clip["llm_signals"] == ["curiosity_gap"]
    assert clip["hook_overlay_meta_pending"] is False
    assert clip["hook_overlay_meta_status"] == "AVAILABLE"
