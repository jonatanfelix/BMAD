import json


def _write_state(job_dir, clip_no, retention, hook_overall, transcript, heuristic, duration, dead_air):
    state = {
        "stages": {
            "MOMENT_SELECTION": {
                "result": {
                    "clips": [
                        {
                            "clip_idx": clip_no,
                            "moment": {
                                "score": heuristic,
                            },
                        }
                    ]
                }
            },
            f"PRE_RENDER_QUALITY_{clip_no}": {
                "result": {
                    "score": transcript,
                }
            },
            f"HOOK_VALIDATE_{clip_no}": {
                "result": {
                    "hook_text": f"Hook for clip {clip_no}",
                    "grade": {
                        "overall": hook_overall,
                        "verdict": "ACCEPT",
                    },
                }
            },
            "APPROVAL": {
                "result": {
                    "clips": [
                        {
                            "clip_idx": clip_no,
                            "upload_gate": {
                                "metrics": {
                                    "retention_score": retention,
                                    "duration": duration,
                                    "dead_air_ratio": dead_air,
                                }
                            },
                        }
                    ]
                }
            },
        }
    }
    (job_dir / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def test_drain_pending_uploads_prefers_higher_viral_priority(monkeypatch, tmp_path):
    from bmad_mcp.tools import orchestration
    from modules import upload_priority

    jobs_dir = tmp_path / "jobs"
    job_low = jobs_dir / "job_low"
    job_high = jobs_dir / "job_high"
    job_low.mkdir(parents=True, exist_ok=True)
    job_high.mkdir(parents=True, exist_ok=True)

    _write_state(job_low, clip_no=1, retention=56, hook_overall=8, transcript=55, heuristic=0.58, duration=48.0, dead_air=0.09)
    _write_state(job_high, clip_no=1, retention=82, hook_overall=9, transcript=84, heuristic=0.86, duration=34.0, dead_air=0.01)

    monkeypatch.setattr(upload_priority, "JOBS_DIR", jobs_dir)
    monkeypatch.setattr(
        orchestration.db,
        "list_pending_uploads",
        lambda limit=50: [
            {"upload_id": 1, "job_id": "job_low", "clip_no": 1, "title": "low", "privacy": "public", "status": "QUEUED", "created_at": "2026-03-06 08:00:00"},
            {"upload_id": 2, "job_id": "job_high", "clip_no": 1, "title": "high", "privacy": "public", "status": "QUEUED", "created_at": "2026-03-06 08:01:00"},
        ],
    )

    upload_order = []
    monkeypatch.setattr(
        orchestration,
        "bmad_upload_clip_to_youtube",
        lambda job_id, clip_no, title, privacy: upload_order.append(job_id) or {"status": "UPLOADED"},
    )
    monkeypatch.setattr(orchestration.db, "update_upload_status", lambda job_id, clip_no, status: None)

    result = orchestration._drain_pending_uploads(max_uploads=2, upload_privacy="public")

    assert result["uploaded"] == 2
    assert upload_order == ["job_high", "job_low"]
