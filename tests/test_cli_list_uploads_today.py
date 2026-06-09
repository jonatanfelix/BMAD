def test_cli_list_uploads_today_formats_urls(monkeypatch, capsys):
    import bmad_cli

    # Fake DB data
    monkeypatch.setattr(
        bmad_cli.db,
        "list_uploads",
        lambda date=None, limit=20: [
            {
                "upload_id": 1,
                "job_id": "job_1",
                "clip_no": 2,
                "youtube_video_id": "abc123",
                "title": "t",
                "privacy": "public",
                "status": "UPLOADED",
                "created_at": "2026-02-23 00:00:00",
            }
        ],
    )

    monkeypatch.setattr(bmad_cli.sys, "argv", ["bmad_cli.py", "list_uploads_today", "--limit", "5"])
    bmad_cli.main()

    out = capsys.readouterr().out
    assert "youtube.com/shorts/abc123" in out
