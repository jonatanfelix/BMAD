import json


class _FakeResp:
    def __init__(self, body: str, status: int = 200):
        self._body = body.encode("utf-8")
        self.status = status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_api_json_posts_json_payload(monkeypatch):
    import bmad_cli

    seen = {}

    def fake_urlopen(req, timeout=20):
        seen["url"] = req.full_url
        seen["method"] = req.get_method()
        data = req.data
        seen["data"] = data.decode("utf-8") if data else None
        headers = {k.lower(): v for (k, v) in req.header_items()}
        seen["content_type"] = headers.get("content-type")
        return _FakeResp(json.dumps({"ok": True}))

    monkeypatch.setattr(bmad_cli.urllib.request, "urlopen", fake_urlopen)

    res = bmad_cli._api_json("http://127.0.0.1:5000", "/submit", method="POST", payload={"a": 1})
    assert res == {"ok": True}
    assert seen["url"].endswith("/submit")
    assert seen["method"] == "POST"
    assert json.loads(seen["data"]) == {"a": 1}
    assert seen["content_type"] == "application/json"


def test_api_json_handles_http_error_json_body(monkeypatch):
    import bmad_cli

    class FakeHTTPError(bmad_cli.urllib.error.HTTPError):
        def __init__(self):
            super().__init__("http://x", 400, "Bad", hdrs=None, fp=None)

        def read(self):
            return b'{"error":"bad"}'

    def fake_urlopen(req, timeout=20):
        raise FakeHTTPError()

    monkeypatch.setattr(bmad_cli.urllib.request, "urlopen", fake_urlopen)
    res = bmad_cli._api_json("http://127.0.0.1:5000", "/x", method="GET")
    assert res["error"] == "bad"
    assert res["status"] == 400


def test_sync_pending_for_openclaw_adds_display_contract_and_recommendation():
    import bmad_cli

    payload = {
        "job_id": "job_test",
        "clips": [
            {
                "clip_idx": 1,
                "llm_verdict": "moderate",
                "llm_hook_score": 6.8,
                "llm_signals": {"curiosity_gap": 0.8, "noise": 0.0},
                "candidate_title": "Judul A",
                "upload_gate": {"ok": True},
            },
            {
                "clip_idx": 2,
                "llm_verdict": "strong",
                "llm_hook_score": 8.2,
                "llm_signals": ["curiosity_gap", "specificity"],
                "candidate_title": "Judul B",
                "upload_gate": {"ok": True},
            },
        ],
    }

    out = bmad_cli._sync_pending_for_openclaw(payload)
    assert out["openclaw_contract"]["auto_filtering_applied"] is False
    assert out["openclaw_contract"]["llm_signals_shape"] == "list[str]"
    assert out["openclaw_recommended_order"][0] == 2
    assert out["clips"][0]["llm_signals"] == ["curiosity_gap"]


def test_cli_api_pending_clips_enriches_openclaw_fields(monkeypatch, capsys):
    import bmad_cli

    def fake_api_json(base, path, method="GET", payload=None, timeout=20):
        assert path.endswith("/api/v1/jobs/job_x/clips/pending")
        return {
            "job_id": "job_x",
            "clips": [
                {"clip_idx": 7, "llm_verdict": "strong", "llm_hook_score": 8.9, "llm_signals": ["curiosity_gap"]}
            ],
        }

    monkeypatch.setattr(bmad_cli, "_api_json", fake_api_json)
    monkeypatch.setattr(bmad_cli.sys, "argv", ["bmad_cli.py", "api_pending_clips", "job_x"])

    bmad_cli.main()
    out = json.loads(capsys.readouterr().out)
    assert out["job_id"] == "job_x"
    assert out["openclaw_contract"]["mode"] == "display_with_recommendation"
    assert out["openclaw_recommended_order"] == [7]


def test_cli_api_status_alias_maps_to_status_compact(monkeypatch, capsys):
    import bmad_cli

    seen = {}

    def fake_api_json(base, path, method="GET", payload=None, timeout=20):
        seen["path"] = path
        return {"pending": [], "queue": [], "running_count": 0}

    monkeypatch.setattr(bmad_cli, "_api_json", fake_api_json)
    monkeypatch.setattr(
        bmad_cli.sys,
        "argv",
        [
            "bmad_cli.py",
            "api_status",
            "--pending_limit",
            "1",
            "--queue_limit",
            "5",
        ],
    )

    bmad_cli.main()
    out = capsys.readouterr().out
    assert '"running_count": 0' in out
    assert seen["path"].startswith("/api/status_compact?")
