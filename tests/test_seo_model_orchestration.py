def test_generate_seo_metadata_uses_model_generator_and_reviewer(monkeypatch):
    from modules import youtube_uploader as mod

    calls = []

    def fake_llm_call(provider_name, model_name, prompt, timeout_sec, config):
        calls.append((provider_name, model_name, prompt))
        if len(calls) == 1:
            return {
                "variants": [
                    {
                        "variant_id": 1,
                        "title": "Misalnya kita pernah KPR dan sebagainya",
                        "description": "desc 1",
                        "tags": ["a", "b"],
                    },
                    {
                        "variant_id": 2,
                        "title": "Efek Halving Bitcoin Bukan Instan? Ini Penjelasannya #shorts",
                        "description": "desc 2",
                        "tags": ["bitcoin", "halving", "shorts"],
                    },
                ]
            }
        return {
            "decision": "ACCEPT",
            "winner_variant_id": 2,
            "winner_score": 8.9,
            "reason": "Most specific and strongest scroll stop",
        }

    monkeypatch.setattr(mod, "_seo_llm_json_call", fake_llm_call)

    cfg = {
        "youtube": {
            "seo_generation": {
                "enabled": True,
                "strict_model_only": True,
                "generator": {"provider": "gemini_cli", "model": "gemini-2.5-flash", "variant_count": 2},
                "reviewer": {"provider": "openclaw_glm", "model": "zai/glm-4.7", "min_score": 7.5},
            }
        }
    }

    res = mod.generate_seo_metadata(
        provider=None,
        clip_title="Podcast Bitcoin",
        hook_text="Bitcoin tidak selalu naik cepat setelah halving.",
        content_type="finance",
        config=cfg,
    )

    assert res["ok"] is True
    assert res["title"] == "Efek Halving Bitcoin Bukan Instan? Ini Penjelasannya #shorts"
    assert calls[0][0] == "gemini_cli"
    assert calls[0][1] == "gemini-2.5-flash"
    assert calls[1][0] == "openclaw_glm"
    assert calls[1][1] == "zai/glm-4.7"


def test_generate_seo_metadata_rejects_instead_of_manual_fallback(monkeypatch):
    from modules import youtube_uploader as mod

    def fake_llm_call(provider_name, model_name, prompt, timeout_sec, config):
        if "winner_variant_id" in prompt:
            return {
                "decision": "REJECT",
                "winner_variant_id": None,
                "winner_score": 5.2,
                "reason": "All variants are vague",
            }
        return {
            "variants": [
                {
                    "variant_id": 1,
                    "title": "Misalnya kita pernah KPR dan sebagainya",
                    "description": "desc 1",
                    "tags": ["a", "b"],
                }
            ]
        }

    monkeypatch.setattr(mod, "_seo_llm_json_call", fake_llm_call)

    cfg = {
        "youtube": {
            "seo_generation": {
                "enabled": True,
                "strict_model_only": True,
                "generator": {"provider": "gemini_cli", "model": "gemini-2.5-flash", "variant_count": 1},
                "reviewer": {"provider": "gemini_cli", "model": "gemini-2.5-pro", "min_score": 7.5},
            }
        }
    }

    res = mod.generate_seo_metadata(
        provider=None,
        clip_title="Podcast KPR",
        hook_text="Misalnya kita pernah KPR dan sebagainya.",
        content_type="finance",
        config=cfg,
    )

    assert res["ok"] is False
    assert res["status"] == "HOLD_REQUIRED"
    assert "fallback" not in (res.get("error") or "").lower()
    assert not res.get("title")


def test_generate_seo_metadata_rejects_invalid_variant_shape(monkeypatch):
    from modules import youtube_uploader as mod

    def fake_llm_call(provider_name, model_name, prompt, timeout_sec, config):
        if "winner_variant_id" in prompt:
            return {
                "decision": "ACCEPT",
                "winner_variant_id": 1,
                "winner_score": 9.1,
                "reason": "best available",
            }
        return {
            "variants": [
                {
                    "variant_id": 1,
                    "title": "x" * 90,
                    "description": "desc without shorts marker",
                    "tags": ["one", "two"],
                }
            ]
        }

    monkeypatch.setattr(mod, "_seo_llm_json_call", fake_llm_call)

    res = mod.generate_seo_metadata(
        provider=None,
        clip_title="Podcast Bitcoin",
        hook_text="Bitcoin tidak selalu naik cepat setelah halving.",
        content_type="finance",
        config={"youtube": {"seo_generation": {"enabled": True, "strict_model_only": True}}},
    )

    assert res["ok"] is False
    assert res["status"] == "HOLD_REQUIRED"


def test_seo_llm_json_call_accepts_zero_returncode_even_with_stderr(monkeypatch):
    from modules import youtube_uploader as mod

    class Proc:
        returncode = 0
        stdout = "```json\n{\"ok\": true}\n```\n"
        stderr = "Loaded cached credentials.\n"

    monkeypatch.setattr(mod.subprocess, "run", lambda *args, **kwargs: Proc())

    obj = mod._seo_llm_json_call("gemini_cli", "gemini-2.5-flash", "prompt", 30, config={})

    assert obj == {"ok": True}


def test_generate_seo_metadata_regenerates_after_reviewer_reject(monkeypatch):
    from modules import youtube_uploader as mod

    calls = []

    def fake_llm_call(provider_name, model_name, prompt, timeout_sec, config):
        calls.append((provider_name, model_name, prompt))
        if len(calls) == 1:
            return {
                "variants": [
                    {
                        "variant_id": 1,
                        "title": "Judul lemah #shorts",
                        "description": "desc 1",
                        "tags": ["a", "b", "c"],
                    }
                ]
            }
        if len(calls) == 2:
            return {
                "decision": "REJECT",
                "winner_variant_id": None,
                "winner_score": 5.5,
                "reason": "Too vague and generic",
            }
        if len(calls) == 3:
            return {
                "variants": [
                    {
                        "variant_id": 1,
                        "title": "Cara Modus OTP Bobol Rekening Saat THR #shorts",
                        "description": "desc 2",
                        "tags": ["otp", "thr", "scam"],
                    }
                ]
            }
        return {
            "decision": "ACCEPT",
            "winner_variant_id": 1,
            "winner_score": 8.7,
            "reason": "Specific enough",
        }

    monkeypatch.setattr(mod, "_seo_llm_json_call", fake_llm_call)

    cfg = {
        "youtube": {
            "seo_generation": {
                "enabled": True,
                "strict_model_only": True,
                "max_regeneration_rounds": 2,
                "generator": {"provider": "gemini_cli", "model": "gemini-2.5-flash", "variant_count": 1},
                "reviewer": {"provider": "openclaw_glm", "model": "zai/glm-4.7", "min_score": 7.5},
            }
        }
    }

    res = mod.generate_seo_metadata(
        provider=None,
        clip_title="Podcast OTP",
        hook_text="Gimana modus social engineering bisa bobol OTP-mu?",
        content_type="finance",
        config=cfg,
    )

    assert res["ok"] is True
    assert res["title"] == "Cara Modus OTP Bobol Rekening Saat THR #shorts"
    assert len(calls) == 4
    assert "Previous reviewer feedback" in calls[2][2]


def test_generate_seo_metadata_holds_after_all_regeneration_rounds_fail(monkeypatch):
    from modules import youtube_uploader as mod

    calls = []

    def fake_llm_call(provider_name, model_name, prompt, timeout_sec, config):
        calls.append((provider_name, model_name, prompt))
        if "winner_variant_id" in prompt:
            return {
                "decision": "REJECT",
                "winner_variant_id": None,
                "winner_score": 5.1,
                "reason": "Still weak",
            }
        return {
            "variants": [
                {
                    "variant_id": 1,
                    "title": "Judul lemah #shorts",
                    "description": "desc 1",
                    "tags": ["a", "b", "c"],
                }
            ]
        }

    monkeypatch.setattr(mod, "_seo_llm_json_call", fake_llm_call)

    cfg = {
        "youtube": {
            "seo_generation": {
                "enabled": True,
                "strict_model_only": True,
                "max_regeneration_rounds": 2,
                "generator": {"provider": "gemini_cli", "model": "gemini-2.5-flash", "variant_count": 1},
                "reviewer": {"provider": "openclaw_glm", "model": "zai/glm-4.7", "min_score": 7.5},
            }
        }
    }

    res = mod.generate_seo_metadata(
        provider=None,
        clip_title="Podcast OTP",
        hook_text="Gimana modus social engineering bisa bobol OTP-mu?",
        content_type="finance",
        config=cfg,
    )

    assert res["ok"] is False
    assert res["status"] == "HOLD_REQUIRED"
    assert res["error"] == "Still weak"
    assert len(calls) == 4
