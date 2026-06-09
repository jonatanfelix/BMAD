from runner import _sanitize_short_title, _choose_upload_title


def test_sanitize_short_title_replaces_generic_clip_job_title():
    src = "Judul Asli Video Panjang"
    assert _sanitize_short_title("🔥 Clip 3 from job_123", src) == ""
    assert _sanitize_short_title("Clip 1 from job_999", src) == ""


def test_sanitize_short_title_keeps_normal_title():
    src = "Judul Asli"
    assert _sanitize_short_title("Kunci Podcasting Berkelanjutan #shorts", src) == "Kunci Podcasting Berkelanjutan #shorts"


def test_choose_upload_title_prefers_transcript_when_seo_generic():
    src = "Judul Asli Video Panjang"
    transcript = "Kita bahas cara investasi saham buat pemula tanpa FOMO."
    chosen = _choose_upload_title("🔥 Clip 3 from job_123", transcript, src)
    assert "Clip" not in chosen
    assert "job_" not in chosen
    assert chosen != src


def test_choose_upload_title_falls_back_to_source_when_transcript_is_weak_fragment():
    src = "Efek Halving Bitcoin Bukan Instan? Ini Penjelasannya"
    transcript = "Misalnya kita pernah KPR dan sebagainya."
    chosen = _choose_upload_title("", transcript, src)
    assert chosen == src
