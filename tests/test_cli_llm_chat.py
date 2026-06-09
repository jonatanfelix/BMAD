def test_cli_llm_chat_returns_choice(monkeypatch, capsys):
    import bmad_cli

    def fake_llm_chat(model, prompt, max_tokens=200):
        return {"model": model, "text": "{" + "\"clip_idx\": 4" + "}", "tokens": 10}

    monkeypatch.setattr(bmad_cli, "bmad_llm_chat", fake_llm_chat)
    monkeypatch.setattr(
        bmad_cli.sys,
        "argv",
        ["bmad_cli.py", "llm_chat", "--model", "zai/glm-4.7", "--max_tokens", "50", "--prompt", "hi"],
    )
    bmad_cli.main()
    out = capsys.readouterr().out
    assert "clip_idx" in out


def test_bmad_llm_chat_fallback_when_provider_fails(monkeypatch):
    import bmad_cli

    class _BadProvider:
        def generate_content(self, prompt: str):
            raise RuntimeError("provider_down")

    monkeypatch.setattr(bmad_cli, "get_provider", lambda _cfg: _BadProvider())

    res = bmad_cli.bmad_llm_chat("zai/glm-4.7", "pick one", max_tokens=80)
    assert res["fallback_used"] is True
    assert "clip_idx" in res["text"]
    assert "warning" in res


def test_cli_llm_chat_command_no_crash_on_provider_error(monkeypatch, capsys):
    import json
    import bmad_cli

    class _BadProvider:
        def generate_content(self, prompt: str):
            raise RuntimeError("provider_timeout")

    monkeypatch.setattr(bmad_cli, "get_provider", lambda _cfg: _BadProvider())
    monkeypatch.setattr(
        bmad_cli.sys,
        "argv",
        ["bmad_cli.py", "llm_chat", "--model", "zai/glm-4.7", "--max_tokens", "50", "--prompt", "hi"],
    )

    bmad_cli.main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["fallback_used"] is True
    assert "clip_idx" in payload["text"]
