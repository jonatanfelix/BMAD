def test_init_db_creates_upload_feature_history_table(tmp_path, monkeypatch):
    import bmad_mcp.db as db

    test_db = tmp_path / "feature_history.db"
    monkeypatch.setattr(db, "MCP_DB_PATH", test_db)
    db.init_db()

    conn = db.get_connection()
    try:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    finally:
        conn.close()

    assert "upload_feature_history" in tables


def test_db_can_record_and_list_upload_feature_history(tmp_path, monkeypatch):
    import bmad_mcp.db as db

    test_db = tmp_path / "feature_history.db"
    monkeypatch.setattr(db, "MCP_DB_PATH", test_db)
    db.init_db()

    conn = db.get_connection()
    try:
        conn.execute(
            "INSERT INTO uploads (job_id, clip_no, youtube_video_id, title, privacy, status) VALUES (?,?,?,?,?,?)",
            ("job_2", 3, "vid123", "Video 3", "public", "UPLOADED"),
        )
        upload_id = conn.execute(
            "SELECT upload_id FROM uploads WHERE job_id='job_2' AND clip_no=3"
        ).fetchone()[0]
        conn.commit()
    finally:
        conn.close()

    saved = db.record_upload_feature_history(
        upload_id=upload_id,
        job_id="job_2",
        clip_no=3,
        source_id="src_1",
        source_video_id="source_vid_1",
        niche="podcast",
        heuristic_score=0.81,
        final_score=0.88,
        transcript_score=82.0,
        hook_score=8.6,
        broad_audience_score=0.77,
        low_context_risk=0.12,
        inside_joke_risk=0.08,
        humor_score=0.21,
        feature_payload={"signals": ["clear_public_payoff", "everyday_stakes"]},
    )
    rows = db.list_upload_feature_history(upload_id=upload_id)

    assert saved["upload_id"] == upload_id
    assert saved["niche"] == "podcast"
    assert rows[0]["final_score"] == 0.88
    assert rows[0]["feature_payload"]["signals"][0] == "clear_public_payoff"


def test_persist_upload_feature_history_use_case_saves_explicit_payload():
    from modules.selection_feedback.use_cases.persist_upload_feature_history import (
        PersistUploadFeatureHistoryInput,
        PersistUploadFeatureHistoryUseCase,
    )

    captured = {}

    class FakeRepo:
        def record_upload_feature_history(self, **kwargs):
            captured.update(kwargs)
            return kwargs

    use_case = PersistUploadFeatureHistoryUseCase(feedback_repo=FakeRepo())
    result = use_case.execute(
        PersistUploadFeatureHistoryInput(
            upload_id=11,
            job_id="job_7",
            clip_no=4,
            source_id="src_7",
            source_video_id="source_vid_7",
            niche="finance",
            feature_payload={
                "heuristic_score": 0.71,
                "final_score": 0.84,
                "transcript_score": 76.0,
                "hook_score": 8.1,
                "broad_audience_score": 0.73,
                "low_context_risk": 0.18,
                "inside_joke_risk": 0.05,
                "humor_score": 0.0,
                "signals": ["broad", "clear"],
            },
        )
    )

    assert result["upload_id"] == 11
    assert captured["final_score"] == 0.84
    assert captured["feature_payload"]["signals"] == ["broad", "clear"]
