def test_viral_detector_uses_transcript_path_even_when_video_api_exists(monkeypatch):
    from modules.legacy.viral_clip_detector_lightweight import ViralClipDetectorLightweight

    class DummyLLM:
        def analyze_video(self, video_path, prompt):
            raise AssertionError("video analysis should not be used")

        def generate_content(self, prompt):
            return '{"clips": []}'

    monkeypatch.setattr(ViralClipDetectorLightweight, "_load_prompt", lambda self, filename: "PROMPT {transcript_with_timestamps}")

    detector = ViralClipDetectorLightweight(
        {
            "prompts": {"lightweight": {}},
            "settings": {"clip_detection": {"duration_by_genre": {}}},
            "clip_detection": {"output": {"max_clips_per_video": 3}},
        },
        DummyLLM(),
    )
    monkeypatch.setattr(detector, "_parse_stage1_response", lambda response, segments, genre, niche_config: ["ok"])

    result = detector._stage1_all_in_one(
        segments=[{"start": 0.0, "end": 5.0, "text": "tes"}],
        genre="default",
        niche_config={},
        video_path="input.mp4",
    )

    assert result == ["ok"]


def test_mark_no_moments_and_abort_updates_state_and_status(monkeypatch):
    import runner as runner_module

    updates = []
    statuses = []

    class DummyStateMgr:
        def update_stage(self, stage, status, result=None):
            updates.append((stage, status, result))

    class DummyLogger:
        def warning(self, msg):
            updates.append(("log", "warning", msg))

    result = runner_module._mark_no_moments_and_abort(
        state_mgr=DummyStateMgr(),
        logger=DummyLogger(),
        reason="No transcript-worthy moments found",
        set_status=lambda status: statuses.append(status),
    )

    assert result is False
    assert any(stage == "MOMENT_SELECTION" and status == "HOLD" for stage, status, _ in updates)
    assert statuses == ["REJECTED"]
