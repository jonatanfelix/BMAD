import json


def test_runner_blocks_non_whitelisted_channel(tmp_path, monkeypatch):
    import runner as runner_module

    # Patch probe to avoid ffprobe dependency
    import modules.source_guard as sg
    monkeypatch.setattr(sg, "probe_video_height", lambda p: 1080)

    def fake_download(url, output_dir, **kwargs):
        out = tmp_path / "job_x"
        out.mkdir(parents=True, exist_ok=True)
        (out / "input.mp4").write_bytes(b"x")
        (out / "info.json").write_text(
            json.dumps({"channel_id": "NOT_ALLOWED", "duration": 4000, "title": "t"}),
            encoding="utf-8",
        )
        return {"channel_id": "NOT_ALLOWED", "duration": 4000, "title": "t", "uploader": "u"}

    monkeypatch.setattr(runner_module, "download_video", fake_download)

    cfg = {
        "paths": {"output_dir": str(tmp_path)},
        "settings": {
            "max_retries": 1,
            "download": {"min_height": 720},
            "source": {"allowed_channel_ids": ["ALLOWED"], "min_duration_sec": 1800},
            "moment_selection": {"enabled": False},
        },
        "downloader": {"provider": "auto"},
    }

    ok = runner_module.run_job("https://youtube.com/watch?v=abc", "job_x", cfg)
    assert ok is False

    state = json.loads((tmp_path / "job_x" / "state.json").read_text(encoding="utf-8"))
    assert state["stages"]["DOWNLOAD"]["status"] == "FAILED"
