from modules.subtitle_generator import SubtitleGenerator
import json


def _base_config():
    return {
        "settings": {
            "subtitle_generation": {
                "enabled": True,
                "words_per_phrase": 4,
                "rendering": {
                    "style": "simple",
                    "hook_overlay": {
                        "enabled": True,
                        "duration_sec": 2.8,
                        "subtitle_density_hook": {
                            "enabled": True,
                            "search_window_start_sec": 1.0,
                            "search_window_end_sec": 8.0,
                            "display_start_sec": 0.5,
                            "display_end_sec": 3.0,
                            "min_phrase_words": 5,
                            "max_phrase_words": 10,
                            "density_threshold": 0.6,
                            "filler_penalty": 0.3,
                            "window_step_sec": 0.2,
                        },
                    },
                },
            }
        }
    }


def test_density_hook_selects_phrase_and_exposes_audit_fields():
    cfg = _base_config()
    gen = SubtitleGenerator(cfg)

    words = [
        {"word": "halo", "start": 0.2, "end": 0.4},
        {"word": "rahasia", "start": 1.1, "end": 1.3},
        {"word": "hemat", "start": 1.35, "end": 1.55},
        {"word": "pajak", "start": 1.6, "end": 1.8},
        {"word": "20", "start": 1.85, "end": 1.95},
        {"word": "juta", "start": 2.0, "end": 2.2},
        {"word": "setahun", "start": 2.25, "end": 2.45},
    ]

    hook_cfg = cfg["settings"]["subtitle_generation"]["rendering"]["hook_overlay"]
    hook_text, meta = gen._build_hook_overlay(words, hook_cfg)

    assert hook_text is not None
    assert meta is not None
    assert meta["hook_density_score"] >= 0.6
    assert meta["hook_phrase_start"] >= 1.0
    assert meta["hook_phrase_end"] <= 8.0
    assert meta["overlay_display_start"] == 0.5
    assert meta["overlay_display_end"] == 3.0
    # phrase location and overlay display are intentionally different semantics
    assert meta["hook_phrase_start"] != meta["overlay_display_start"]


def test_density_hook_rejects_stopword_filler_phrase_under_threshold():
    cfg = _base_config()
    cfg["settings"]["subtitle_generation"]["rendering"]["hook_overlay"]["subtitle_density_hook"]["density_threshold"] = 0.4
    gen = SubtitleGenerator(cfg)

    words = [
        {"word": "yang", "start": 1.1, "end": 1.2},
        {"word": "dan", "start": 1.25, "end": 1.35},
        {"word": "di", "start": 1.4, "end": 1.5},
        {"word": "ke", "start": 1.55, "end": 1.65},
        {"word": "dari", "start": 1.7, "end": 1.8},
        {"word": "itu", "start": 1.85, "end": 1.95},
    ]

    hook_cfg = cfg["settings"]["subtitle_generation"]["rendering"]["hook_overlay"]
    hook_text, meta = gen._build_hook_overlay(words, hook_cfg)
    assert hook_text is None
    assert meta is None


def test_hook_overlay_is_additive_not_replacing_regular_subtitles():
    cfg = _base_config()
    gen = SubtitleGenerator(cfg)

    phrases = [
        {
            "text": "ini subtitle utama",
            "start": 0.6,
            "end": 1.6,
            "words": [
                {"word": "ini", "start": 0.6, "end": 0.8},
                {"word": "subtitle", "start": 0.85, "end": 1.15},
                {"word": "utama", "start": 1.2, "end": 1.6},
            ],
        }
    ]
    ass = gen._generate_ass_content(
        phrases,
        hook_text="HOOK TEST",
        hook_meta={
            "overlay_display_start": 0.5,
            "overlay_display_end": 3.0,
        },
    )

    # Hook overlay line (top-center, layer 10) and normal subtitle line coexist.
    assert "Dialogue: 10," in ass
    assert "Dialogue: 0," in ass
    assert "{\\an8" in ass


def test_hook_overlay_collision_same_timestamp_still_coexists():
    cfg = _base_config()
    gen = SubtitleGenerator(cfg)

    phrases = [
        {
            "text": "subtitle dimulai sama",
            "start": 0.5,
            "end": 1.4,
            "words": [
                {"word": "subtitle", "start": 0.5, "end": 0.8},
                {"word": "dimulai", "start": 0.82, "end": 1.05},
                {"word": "sama", "start": 1.08, "end": 1.4},
            ],
        }
    ]
    ass = gen._generate_ass_content(
        phrases,
        hook_text="HOOK SAME TIME",
        hook_meta={
            "overlay_display_start": 0.5,
            "overlay_display_end": 3.0,
        },
    )

    assert "Dialogue: 10,0:00:00.50" in ass
    assert "Dialogue: 0,0:00:00.50" in ass


def test_llm_hook_hint_is_prioritized_when_alignable():
    cfg = _base_config()
    gen = SubtitleGenerator(cfg)

    words = [
        {"word": "gue", "start": 1.1, "end": 1.25},
        {"word": "kehilangan", "start": 1.26, "end": 1.45},
        {"word": "20", "start": 1.46, "end": 1.56},
        {"word": "juta", "start": 1.57, "end": 1.75},
        {"word": "karena", "start": 1.76, "end": 1.9},
        {"word": "pajak", "start": 1.91, "end": 2.1},
    ]
    hook_cfg = cfg["settings"]["subtitle_generation"]["rendering"]["hook_overlay"]

    hook_text, meta = gen._build_hook_overlay(words, hook_cfg, hook_text_hint="gue kehilangan 20 juta karena pajak")
    assert hook_text == "gue kehilangan 20 juta karena pajak"
    assert meta is not None
    assert meta["source"] == "llm_hint"
    assert meta["hook_phrase_start"] >= 1.0
    assert meta["hint_alignment_score"] >= 0.75


def test_llm_hint_alignment_normalizes_case_and_punctuation():
    cfg = _base_config()
    gen = SubtitleGenerator(cfg)

    words = [
        {"word": "gue", "start": 1.1, "end": 1.25},
        {"word": "nggak", "start": 1.26, "end": 1.45},
        {"word": "nyangka", "start": 1.46, "end": 1.66},
        {"word": "bisa", "start": 1.67, "end": 1.82},
        {"word": "segini", "start": 1.83, "end": 2.05},
    ]
    hook_cfg = cfg["settings"]["subtitle_generation"]["rendering"]["hook_overlay"]

    hook_text, meta = gen._build_hook_overlay(words, hook_cfg, hook_text_hint="Gue nggak nyangka bisa segini!")
    assert hook_text == "Gue nggak nyangka bisa segini!"
    assert meta is not None
    assert meta["source"] == "llm_hint"
    assert meta["hint_alignment_score"] >= 0.99


def test_density_fallback_when_llm_hint_not_alignable():
    cfg = _base_config()
    gen = SubtitleGenerator(cfg)

    words = [
        {"word": "rahasia", "start": 1.1, "end": 1.3},
        {"word": "hemat", "start": 1.35, "end": 1.55},
        {"word": "pajak", "start": 1.6, "end": 1.8},
        {"word": "20", "start": 1.85, "end": 1.95},
        {"word": "juta", "start": 2.0, "end": 2.2},
        {"word": "setahun", "start": 2.25, "end": 2.45},
    ]
    hook_cfg = cfg["settings"]["subtitle_generation"]["rendering"]["hook_overlay"]

    hook_text, meta = gen._build_hook_overlay(words, hook_cfg, hook_text_hint="teks yang tidak ada di transcript")
    assert hook_text is not None
    assert meta is not None
    assert meta["source"] == "density"


def test_density_fallback_when_alignment_score_below_threshold():
    cfg = _base_config()
    cfg["settings"]["subtitle_generation"]["rendering"]["hook_overlay"]["subtitle_density_hook"]["llm_alignment_min_score"] = 0.95
    gen = SubtitleGenerator(cfg)

    words = [
        {"word": "gue", "start": 1.1, "end": 1.25},
        {"word": "kehilangan", "start": 1.26, "end": 1.45},
        {"word": "20", "start": 1.46, "end": 1.56},
        {"word": "juta", "start": 1.57, "end": 1.75},
        {"word": "karena", "start": 1.76, "end": 1.9},
        {"word": "pajak", "start": 1.91, "end": 2.1},
    ]
    hook_cfg = cfg["settings"]["subtitle_generation"]["rendering"]["hook_overlay"]

    # Almost alignable but not full (extra token "banget"), score < 0.95 => fallback to density.
    hook_text, meta = gen._build_hook_overlay(words, hook_cfg, hook_text_hint="gue kehilangan 20 juta karena pajak banget")
    assert hook_text is not None
    assert meta is not None
    assert meta["source"] == "density"


def test_generate_return_meta_is_per_call_not_instance_state(tmp_path):
    cfg = _base_config()
    gen = SubtitleGenerator(cfg)

    transcript = {
        "segments": [
            {
                "start": 0.0,
                "end": 3.2,
                "text": "gue kehilangan 20 juta karena pajak",
                "words": [
                    {"word": "gue", "start": 1.5, "end": 1.65},
                    {"word": "kehilangan", "start": 1.66, "end": 1.85},
                    {"word": "20", "start": 1.86, "end": 1.96},
                    {"word": "juta", "start": 1.97, "end": 2.15},
                    {"word": "karena", "start": 2.16, "end": 2.3},
                    {"word": "pajak", "start": 2.31, "end": 2.5},
                ],
            }
        ]
    }
    tr_path = tmp_path / "tr.json"
    out_path = tmp_path / "subs.ass"
    tr_path.write_text(json.dumps(transcript), encoding="utf-8")

    result = gen.generate(tr_path, out_path, hook_text_hint="gue kehilangan 20 juta karena pajak", return_meta=True)
    assert result["success"] is True
    assert result["hook_overlay_meta"]["source"] == "llm_hint"
    assert not hasattr(gen, "last_hook_overlay_meta")
