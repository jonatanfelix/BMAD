import json
from pathlib import Path


def test_downloader_uses_hd_format_for_ytdlp(tmp_path, monkeypatch):
    import modules.downloader_v2 as dl

    captured = {}

    class FakeYDL:
        def __init__(self, opts):
            captured["opts"] = opts

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def extract_info(self, url, download=True):
            # Simulate yt-dlp output files
            outtmpl = captured["opts"]["outtmpl"]
            video_path = Path(outtmpl + ".mp4")
            info_path = Path(outtmpl + ".info.json")
            video_path.write_bytes(b"fake")
            info_path.write_text(json.dumps({"id": "x", "title": "t"}), encoding="utf-8")
            return {"id": "x", "title": "t"}

    monkeypatch.setattr(dl.yt_dlp, "YoutubeDL", FakeYDL)

    dl.download_video(
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        output_dir=tmp_path,
        max_retries=1,
        provider="yt-dlp",
    )

    fmt = captured["opts"]["format"]
    assert "worstvideo" not in fmt
    assert "height>=720" in fmt
    assert "/best" not in fmt or "height>=720" in fmt
    assert captured["opts"]["merge_output_format"] == "mp4"


def test_downloader_uses_bmad_cookies_and_remote_components(tmp_path, monkeypatch):
    import modules.downloader_v2 as dl

    captured = {}

    class FakeYDL:
        def __init__(self, opts):
            captured["opts"] = opts

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def extract_info(self, url, download=True):
            outtmpl = captured["opts"]["outtmpl"]
            Path(outtmpl + ".mp4").write_bytes(b"fake")
            Path(outtmpl + ".info.json").write_text(json.dumps({"id": "x", "title": "t"}), encoding="utf-8")
            return {"id": "x", "title": "t"}

    monkeypatch.setattr(dl.yt_dlp, "YoutubeDL", FakeYDL)

    dl.download_video(
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        output_dir=tmp_path,
        max_retries=1,
        provider="yt-dlp",
    )

    assert captured["opts"]["cookiefile"].endswith("BMAD\\cookies.txt") or captured["opts"]["cookiefile"].endswith("BMAD/cookies.txt")
    assert captured["opts"]["remote_components"] == ["ejs:github"]
    assert captured["opts"]["extractor_args"]["youtube"]["player-client"] == ["default", "mweb"]


def test_downloader_progress_hook_strips_ansi_percent(tmp_path, monkeypatch):
    import modules.downloader_v2 as dl

    captured = {}
    logs = []

    class DummyLogger:
        def info(self, msg):
            logs.append(("info", msg))

        def warning(self, msg):
            logs.append(("warning", msg))

        def error(self, msg):
            logs.append(("error", msg))

        def debug(self, msg):
            logs.append(("debug", msg))

    class FakeYDL:
        def __init__(self, opts):
            captured["opts"] = opts

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def extract_info(self, url, download=True):
            hook = captured["opts"]["progress_hooks"][0]
            hook({"status": "downloading", "_percent_str": "\x1b[0;94m 10.0%\x1b[0m", "_total_bytes_str": "100MiB"})
            outtmpl = captured["opts"]["outtmpl"]
            Path(outtmpl + ".mp4").write_bytes(b"fake")
            Path(outtmpl + ".info.json").write_text(json.dumps({"id": "x", "title": "t"}), encoding="utf-8")
            return {"id": "x", "title": "t"}

    monkeypatch.setattr(dl.yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(dl, "_probe_video_height", lambda p: 720)
    monkeypatch.setattr("modules.utils.check_cancel", lambda *_a, **_k: None)

    dl.download_video(
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        output_dir=tmp_path,
        max_retries=1,
        provider="yt-dlp",
        job_logger=DummyLogger(),
    )

    assert any(level == "info" and "10.0" in msg for level, msg in logs)
    assert not any(level == "debug" and "Progress hook error" in msg for level, msg in logs)


def test_downloader_falls_back_immediately_on_challenge_error(tmp_path, monkeypatch):
    import modules.downloader_v2 as dl

    calls = {"ytdlp": 0, "pytubefix": 0}

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def extract_info(self, url, download=True):
            calls["ytdlp"] += 1
            raise RuntimeError("n challenge solving failed: Some formats may be missing")

    class FakeStream:
        resolution = "360p"
        title = "fallback"
        filesize = 100

        def download(self, output_path, filename):
            calls["pytubefix"] += 1
            Path(output_path, filename).write_bytes(b"fallback")

    class FakeQuery:
        def filter(self, **kwargs):
            return self

        def order_by(self, *_args, **_kwargs):
            return self

        def desc(self):
            return self

        def first(self):
            return FakeStream()

    class FakeYouTube:
        def __init__(self, url, on_progress_callback=None):
            self.video_id = "vidx"
            self.title = "Fallback Title"
            self.length = 123
            self.publish_date = None
            self.description = "desc"
            self.streams = FakeQuery()

    monkeypatch.setattr(dl.yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(dl, "YouTube", FakeYouTube)
    monkeypatch.setattr(dl, "_probe_video_height", lambda p: 720)

    result = dl.download_video(
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        output_dir=tmp_path,
        max_retries=3,
        provider="auto",
    )

    assert calls["ytdlp"] == 1
    assert calls["pytubefix"] == 1
    assert result["title"] == "Fallback Title"


def test_auth_bot_error_is_blocking():
    import modules.downloader_v2 as dl

    assert dl._is_blocking_ytdlp_error("Sign in to confirm you're not a bot")
    assert dl._is_auth_bot_error("This request was detected as a bot")
