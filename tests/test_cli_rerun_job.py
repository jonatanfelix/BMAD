import json


def test_cli_rerun_job_resubmits_same_url(tmp_path, monkeypatch, capsys):
    import bmad_cli

    job_id = "job_old"
    job_dir = tmp_path / "runtime" / "jobs" / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    (job_dir / "info.json").write_text(
        json.dumps({"id": "abcdefghijk", "webpage_url": "https://www.youtube.com/watch?v=abcdefghijk"}),
        encoding="utf-8",
    )

    # Point BMAD_ROOT to tmp project structure
    monkeypatch.setattr(bmad_cli, "BMAD_ROOT", tmp_path)

    called = {}

    def fake_submit(url, niche="auto", provider="gemini_cli", clips_per_video=None):
        called["url"] = url
        return {"ok": True, "job_id": "job_new"}

    monkeypatch.setattr(bmad_cli, "bmad_submit_job", fake_submit)

    monkeypatch.setattr(bmad_cli.sys, "argv", ["bmad_cli.py", "rerun_job", job_id, "--provider", "groq", "--niche", "auto"])
    bmad_cli.main()

    out = capsys.readouterr().out
    assert called["url"].endswith("abcdefghijk")
    assert "job_new" in out
