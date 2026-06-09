def test_cli_submit_alias_calls_submit_job(monkeypatch, capsys):
    import bmad_cli

    called = {"args": None}

    def fake_submit(url, niche="auto", provider="gemini_cli", clips_per_video=None):
        called["args"] = (url, niche, provider, clips_per_video)
        return {"ok": True, "job_id": "job_test"}

    monkeypatch.setattr(bmad_cli, "bmad_submit_job", fake_submit)

    monkeypatch.setattr(
        bmad_cli.sys,
        "argv",
        [
            "bmad_cli.py",
            "submit",
            "https://example.com",
            "--provider",
            "groq",
            "--niche",
            "auto",
            "--clips_per_video",
            "1",
        ],
    )

    bmad_cli.main()

    out = capsys.readouterr().out
    assert "job_test" in out
    assert called["args"] == ("https://example.com", "auto", "groq", 1)
