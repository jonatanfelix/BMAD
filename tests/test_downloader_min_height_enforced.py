import json
from pathlib import Path


def test_downloader_redownloads_if_existing_source_is_low_res(tmp_path, monkeypatch):
    import modules.downloader_v2 as dl

    # Seed existing low-res files
    video_path = tmp_path / "input.mp4"
    info_path = tmp_path / "info.json"
    video_path.write_bytes(b"fake")
    info_path.write_text(json.dumps({"id": "x", "title": "t"}), encoding="utf-8")

    # First probe: existing file is low-res; later probes: downloaded file is HD
    calls = {"n": 0}

    def probe(p):
        calls["n"] += 1
        return 144 if calls["n"] == 1 else 720

    monkeypatch.setattr(dl, "_probe_video_height", probe)

    captured = {"called": 0}

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def extract_info(self, url, download=True):
            captured["called"] += 1
            # Create new files
            outtmpl = self.opts["outtmpl"]
            Path(outtmpl + ".mp4").write_bytes(b"new")
            Path(outtmpl + ".info.json").write_text(json.dumps({"id": "y", "title": "tt"}), encoding="utf-8")
            return {"id": "y", "title": "tt"}

    monkeypatch.setattr(dl.yt_dlp, "YoutubeDL", FakeYDL)
    dl.download_video("https://example.com", tmp_path, max_retries=1, provider="yt-dlp", min_height=720)
    assert captured["called"] == 1


def test_downloader_raises_if_download_below_min_height(tmp_path, monkeypatch):
    import modules.downloader_v2 as dl

    # Always report low height
    monkeypatch.setattr(dl, "_probe_video_height", lambda p: 360)

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def extract_info(self, url, download=True):
            outtmpl = self.opts["outtmpl"]
            Path(outtmpl + ".mp4").write_bytes(b"new")
            Path(outtmpl + ".info.json").write_text(json.dumps({"id": "y", "title": "tt"}), encoding="utf-8")
            return {"id": "y", "title": "tt"}

    monkeypatch.setattr(dl.yt_dlp, "YoutubeDL", FakeYDL)

    try:
        dl.download_video("https://example.com", tmp_path, max_retries=1, provider="yt-dlp", min_height=720)
        assert False, "Expected download_video to raise on low-res"
    except RuntimeError as e:
        assert "too low-res" in str(e)


def test_downloader_raises_when_ffprobe_unknown_but_ytdlp_height_is_low(tmp_path, monkeypatch):
    import modules.downloader_v2 as dl

    # ffprobe unavailable/unknown
    monkeypatch.setattr(dl, "_probe_video_height", lambda p: 0)

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def extract_info(self, url, download=True):
            outtmpl = self.opts["outtmpl"]
            Path(outtmpl + ".mp4").write_bytes(b"new")
            Path(outtmpl + ".info.json").write_text(json.dumps({"id": "y", "title": "tt"}), encoding="utf-8")
            return {"id": "y", "title": "tt", "height": 144}

    monkeypatch.setattr(dl.yt_dlp, "YoutubeDL", FakeYDL)

    try:
        dl.download_video("https://example.com", tmp_path, max_retries=1, provider="yt-dlp", min_height=720)
        assert False, "Expected download_video to raise on low-res (from yt-dlp info)"
    except RuntimeError as e:
        assert "too low-res" in str(e)


def test_downloader_allows_when_ffprobe_unknown_but_ytdlp_height_meets_min(tmp_path, monkeypatch):
    import modules.downloader_v2 as dl

    monkeypatch.setattr(dl, "_probe_video_height", lambda p: 0)

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def extract_info(self, url, download=True):
            outtmpl = self.opts["outtmpl"]
            Path(outtmpl + ".mp4").write_bytes(b"new")
            Path(outtmpl + ".info.json").write_text(json.dumps({"id": "y", "title": "tt"}), encoding="utf-8")
            return {"id": "y", "title": "tt", "height": 720}

    monkeypatch.setattr(dl.yt_dlp, "YoutubeDL", FakeYDL)

    dl.download_video("https://example.com", tmp_path, max_retries=1, provider="yt-dlp", min_height=720)
