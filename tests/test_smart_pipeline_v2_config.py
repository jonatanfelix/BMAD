from unittest.mock import patch
import json


def test_smart_pipeline_v2_uses_semantic_chunking_config(tmp_path):
    from modules.smart_pipeline_v2 import SmartPipelineV2

    cfg = {
        "settings": {
            "smart_v2": {
                "asr": {},
                "semantic_chunking": {"min_duration": 3.0, "max_duration": 9.0, "pause_threshold": 0.9},
            }
        }
    }

    audio = tmp_path / "a.wav"
    audio.write_bytes(b"x")
    job_dir = tmp_path / "job"
    job_dir.mkdir()

    with patch("modules.smart_pipeline_v2.SemanticChunker") as MockChunker:
        # Stop early by patching ASRStreamer to not run real transcription
        with patch("modules.smart_pipeline_v2.ASRStreamer") as MockASR:
            MockASR.return_value.transcribe_file.return_value = []
            MockChunker.return_value.chunk_transcript.return_value = []
            with patch("modules.smart_pipeline_v2.EmbeddingEngine") as MockEmb:
                MockEmb.return_value.process_chunks.return_value = []
                with patch("modules.smart_pipeline_v2.CandidateBuilder") as MockBuilder:
                    MockBuilder.return_value.build_candidates.return_value = []
                    with patch("modules.smart_pipeline_v2.CandidateScorer") as MockScorer:
                        MockScorer.return_value.score_candidates.return_value = []

                        p = SmartPipelineV2(cfg, audio_path=audio, job_dir=job_dir)
                        p.run(llm_provider=None)

        # Ensure SemanticChunker constructed with config values
        _, kwargs = MockChunker.call_args
        assert kwargs["min_duration"] == 3.0
        assert kwargs["max_duration"] == 9.0
        assert kwargs["pause_threshold"] == 0.9


def test_smart_pipeline_v2_generates_candidate_title_and_niche_metadata(tmp_path):
    from modules.smart_pipeline_v2 import SmartPipelineV2

    cfg = {
        "niche": "finance",
        "settings": {
            "smart_v2": {
                "asr": {},
                "semantic_chunking": {"min_duration": 2.0, "max_duration": 10.0, "pause_threshold": 0.5},
            }
        },
        "hardware": {"device": "cpu"},
    }

    audio = tmp_path / "a.wav"
    audio.write_bytes(b"x")
    job_dir = tmp_path / "job2"
    job_dir.mkdir()

    with patch("modules.smart_pipeline_v2.ASRStreamer") as MockASR:
        MockASR.return_value.transcribe_file.return_value = []
        with patch("modules.smart_pipeline_v2.SemanticChunker") as MockChunker:
            MockChunker.return_value.chunk_transcript.return_value = []
            with patch("modules.smart_pipeline_v2.EmbeddingEngine") as MockEmb:
                MockEmb.return_value.process_chunks.return_value = []
                with patch("modules.smart_pipeline_v2.CandidateBuilder") as MockBuilder:
                    MockBuilder.return_value.build_candidates.return_value = [{"start": 0.0, "end": 8.0, "text": "dummy"}]
                    with patch("modules.smart_pipeline_v2.CandidateScorer") as MockScorer:
                        MockScorer.return_value.score_candidates.return_value = [
                            {
                                "start": 0.0,
                                "end": 8.0,
                                "text": "gue kehilangan 20 juta karena pajak yang salah",
                                "score": 0.92,
                                "llm_hook_text": "gue kehilangan 20 juta karena pajak",
                                "llm_hook_score": 8.4,
                                "llm_verdict": "strong",
                                "llm_signals": {"curiosity_gap": 0.9, "noise": 0.0},
                            }
                        ]

                        p = SmartPipelineV2(cfg, audio_path=audio, job_dir=job_dir)
                        p.run(llm_provider=None)

    moments = json.loads((job_dir / "moments.json").read_text(encoding="utf-8")).get("moments", [])
    assert len(moments) == 1
    m = moments[0]
    assert isinstance(m.get("candidate_title"), str) and len(m.get("candidate_title")) > 0
    assert m.get("niche") == "finance"
    assert m.get("llm_signals") == ["curiosity_gap"]


def test_smart_pipeline_v2_candidate_title_follows_rerank_winner(tmp_path):
    from modules.smart_pipeline_v2 import SmartPipelineV2

    cfg = {
        "niche": "podcast",
        "settings": {
            "smart_v2": {
                "asr": {},
                "semantic_chunking": {"min_duration": 2.0, "max_duration": 10.0, "pause_threshold": 0.5},
            }
        },
        "hardware": {"device": "cpu"},
    }

    audio = tmp_path / "a.wav"
    audio.write_bytes(b"x")
    job_dir = tmp_path / "job3"
    job_dir.mkdir()

    with patch("modules.smart_pipeline_v2.ASRStreamer") as MockASR:
        MockASR.return_value.transcribe_file.return_value = []
        with patch("modules.smart_pipeline_v2.SemanticChunker") as MockChunker:
            MockChunker.return_value.chunk_transcript.return_value = []
            with patch("modules.smart_pipeline_v2.EmbeddingEngine") as MockEmb:
                MockEmb.return_value.process_chunks.return_value = []
                with patch("modules.smart_pipeline_v2.CandidateBuilder") as MockBuilder:
                    MockBuilder.return_value.build_candidates.return_value = [{"start": 0.0, "end": 8.0, "text": "dummy"}]
                    with patch("modules.smart_pipeline_v2.CandidateScorer") as MockScorer:
                        MockScorer.return_value.score_candidates.return_value = [
                            {
                                "start": 0.0,
                                "end": 8.0,
                                "text": "alpha candidate",
                                "llm_hook_text": "alpha hook",
                                "score": 0.95,
                            },
                            {
                                "start": 10.0,
                                "end": 20.0,
                                "text": "beta candidate",
                                "llm_hook_text": "beta hook menang rerank",
                                "score": 0.70,
                            },
                        ]
                        with patch("modules.smart_pipeline_v2.GeminiReranker") as MockReranker:
                            MockReranker.return_value.rerank_candidates.return_value = [
                                {
                                    "final_start": 10.0,
                                    "final_end": 20.0,
                                    "text": "beta candidate",
                                    "llm_hook_text": "beta hook menang rerank",
                                    "llm_verdict": "moderate",
                                    "llm_signals": ["curiosity_gap"],
                                    "score": 0.7,
                                }
                            ]

                            p = SmartPipelineV2(cfg, audio_path=audio, job_dir=job_dir)
                            p.run(llm_provider=object())

    moments = json.loads((job_dir / "moments.json").read_text(encoding="utf-8")).get("moments", [])
    assert len(moments) == 1
    title = str(moments[0].get("candidate_title") or "")
    assert "beta" in title.lower()
    assert "alpha" not in title.lower()
