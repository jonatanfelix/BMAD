import json


def test_cli_list_channel_uploads_without_arg_uses_allowlist(monkeypatch, capsys):
    import bmad_cli

    monkeypatch.setattr(bmad_cli, "_load_allowed_channel_ids", lambda: ["UC_A", "UC_B"])

    def _fake_list(channel_id, max_results=15):
        return {
            "items": [
                {
                    "source_id": f"{channel_id}_1",
                    "url": f"https://youtube.com/watch?v={channel_id}_1",
                    "title": "x",
                    "published_at": "",
                    "channel_id": channel_id,
                }
            ],
            "count": 1,
            "source": "mock",
        }

    monkeypatch.setattr(bmad_cli, "yt_list_new_uploads", _fake_list)
    monkeypatch.setattr(bmad_cli.sys, "argv", ["bmad_cli.py", "list_channel_uploads", "--max_results", "2"])

    bmad_cli.main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 2
    assert len(payload["items"]) == 2
    assert len(payload["channels"]) == 2


def test_cli_list_channel_uploads_without_arg_and_no_allowlist(monkeypatch, capsys):
    import bmad_cli

    monkeypatch.setattr(bmad_cli, "_load_allowed_channel_ids", lambda: [])
    monkeypatch.setattr(bmad_cli.sys, "argv", ["bmad_cli.py", "list_channel_uploads"])

    bmad_cli.main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 0
    assert payload["warning"] == "channel_id_missing_and_no_allowed_channel_ids"


def test_cli_list_channel_uploads_normalizes_error_to_warning(monkeypatch, capsys):
    import bmad_cli

    monkeypatch.setattr(bmad_cli, "yt_list_new_uploads", lambda *_a, **_k: {"error": "rss_fail"})
    monkeypatch.setattr(bmad_cli.sys, "argv", ["bmad_cli.py", "list_channel_uploads", "UC_X"])

    bmad_cli.main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 0
    assert payload["channel_id"] == "UC_X"
    assert payload["warning"] == "rss_fail"
