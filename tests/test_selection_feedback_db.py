from pathlib import Path


def test_init_db_creates_selection_feedback_tables(tmp_path, monkeypatch):
    import bmad_mcp.db as db

    test_db = tmp_path / "selection_feedback.db"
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

    assert "upload_performance_snapshots" in tables
    assert "upload_outcomes" in tables
    assert "selection_weight_recommendations" in tables
    assert "selection_weights" in tables


def test_db_can_save_snapshot_outcome_and_weight_recommendation(tmp_path, monkeypatch):
    import bmad_mcp.db as db

    test_db = tmp_path / "selection_feedback.db"
    monkeypatch.setattr(db, "MCP_DB_PATH", test_db)
    db.init_db()

    conn = db.get_connection()
    try:
        conn.execute(
            "INSERT INTO uploads (job_id, clip_no, youtube_video_id, title, privacy, status) VALUES (?,?,?,?,?,?)",
            ("job_1", 1, "abc123", "Video 1", "public", "UPLOADED"),
        )
        upload_id = conn.execute(
            "SELECT upload_id FROM uploads WHERE job_id='job_1' AND clip_no=1"
        ).fetchone()[0]
        conn.commit()
    finally:
        conn.close()

    snapshot = db.record_upload_performance_snapshot(
        upload_id=upload_id,
        job_id="job_1",
        clip_no=1,
        youtube_video_id="abc123",
        observed_at="2026-03-08T10:00:00",
        published_at="2026-03-08T09:00:00",
        age_hours=1.0,
        views=150,
        likes=20,
        comments=4,
        view_velocity_per_hour=150.0,
        engagement_rate=0.16,
    )
    outcome = db.record_upload_outcome(
        upload_id=upload_id,
        job_id="job_1",
        clip_no=1,
        youtube_video_id="abc123",
        label="winner",
        confidence=0.85,
        baseline_percentile=0.92,
        reason="high view velocity",
        classified_at="2026-03-08T10:05:00",
    )
    recommendation = db.record_selection_weight_recommendation(
        scope="global",
        dimension="broad_audience",
        direction="increase",
        delta=0.03,
        reason="winner clips over-index on broad audience",
        sample_size=12,
    )

    snapshots = db.list_upload_performance_snapshots(upload_id)
    saved_outcome = db.get_upload_outcome(upload_id)
    recommendations = db.list_selection_weight_recommendations(status="PENDING")

    assert snapshot["upload_id"] == upload_id
    assert outcome["label"] == "winner"
    assert recommendation["dimension"] == "broad_audience"
    assert len(snapshots) == 1
    assert snapshots[0]["views"] == 150
    assert saved_outcome["baseline_percentile"] == 0.92
    assert recommendations[0]["scope"] == "global"


def test_db_can_upsert_selection_weight(tmp_path, monkeypatch):
    import bmad_mcp.db as db

    test_db = tmp_path / "selection_feedback.db"
    monkeypatch.setattr(db, "MCP_DB_PATH", test_db)
    db.init_db()

    first = db.upsert_selection_weight(
        scope="global",
        dimension="broad_audience",
        value=0.15,
        updated_at="2026-03-08T11:00:00",
    )
    second = db.upsert_selection_weight(
        scope="global",
        dimension="broad_audience",
        value=0.18,
        updated_at="2026-03-08T12:00:00",
    )

    weights = db.list_selection_weights(scope="global")

    assert first["value"] == 0.15
    assert second["value"] == 0.18
    assert len(weights) == 1
    assert weights[0]["dimension"] == "broad_audience"
    assert weights[0]["value"] == 0.18
