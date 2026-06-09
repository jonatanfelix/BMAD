import json


def _write_transcript(path, text, words):
    seg = {
        "id": 1,
        "start": 0.0,
        "end": words[-1][2] if words else 0.0,
        "text": text,
        "words": [{"word": w[0], "start": w[1], "end": w[2]} for w in words],
    }
    path.write_text(json.dumps({"segments": [seg]}), encoding="utf-8")


def test_upload_gate_blocks_long_duration(tmp_path):
    from modules.upload_quality_gate import evaluate_clip_for_upload

    jd = tmp_path
    t = jd / "transcript_1.json"
    # words spread to 70s
    words = [("ini", 0.0, 0.2), ("dia", 10.0, 10.2), ("akhir", 69.5, 69.9)]
    _write_transcript(t, "ini dia akhir", words)
    ok, reasons, metrics = evaluate_clip_for_upload(jd, 1, config={"settings": {"upload_gate": {"max_duration_sec": 60}}})
    assert ok is False
    assert any(r.startswith("GATE_DURATION_LONG") for r in reasons)
    assert metrics["retention_score"] >= 0


def test_upload_gate_blocks_drop_from_clarity_if_present(tmp_path):
    from modules.upload_quality_gate import evaluate_clip_for_upload

    jd = tmp_path
    (jd / "transcript_1.json").write_text(json.dumps({"segments": [{"id": 1, "start": 0, "end": 5, "text": "ini dia", "words": [{"word": "ini", "start": 0, "end": 0.2}]}]}), encoding="utf-8")
    (jd / "clarity_report.json").write_text(json.dumps({"clips": [{"clip_no": 1, "decision": "DROP"}]}), encoding="utf-8")

    ok, reasons, _metrics = evaluate_clip_for_upload(jd, 1, config={"settings": {"upload_gate": {"use_clarity_if_present": True}}})
    assert ok is False
    assert "CLARITY_DROP" in reasons


def test_gate_clip_list_attaches_gate_metadata(tmp_path):
    from modules.upload_quality_gate import gate_clip_list

    jd = tmp_path
    t = jd / "transcript_1.json"
    # Keep this test focused on list gating + metadata attachment.
    # Use lenient thresholds to avoid coupling to heuristic scoring.
    words = [("gas", 0.1, 0.2), ("ini", 0.3, 0.4), ("faktanya", 0.5, 0.8), ("nih", 19.7, 19.9)]
    _write_transcript(t, "gas ini faktanya nih", words)

    passed, blocked = gate_clip_list(
        jd,
        [{"clip_idx": 1, "path": "out.mp4", "moment": {"transcript": "gas ini faktanya nih"}}],
        config={
            "settings": {
                "upload_gate": {
                    "min_duration_sec": 15,
                    "max_duration_sec": 60,
                    "min_retention_score": 1,
                    "max_dead_air_ratio": 1.0,
                    "max_initial_silence_sec": 10.0,
                    "min_hook": 0.01,
                }
            }
        },
    )
    assert blocked == []
    assert len(passed) == 1
    assert passed[0]["clip_idx"] == 1
    assert "upload_gate" in passed[0]
    assert passed[0]["upload_gate"]["ok"] is True


def test_gate_clip_list_can_be_disabled(tmp_path):
    from modules.upload_quality_gate import gate_clip_list

    passed, blocked = gate_clip_list(tmp_path, [{"clip_idx": 999, "path": "out.mp4"}], config={"settings": {"upload_gate": {"enabled": False}}})
    assert len(passed) == 1
    assert blocked == []
