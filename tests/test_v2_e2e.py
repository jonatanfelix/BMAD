import sys
import os
import json
import logging
import shutil
import unittest
from unittest.mock import patch, MagicMock
from pathlib import Path

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import runner
from modules.legacy.llm_provider import LLMProvider

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("TestE2E")

class MockLLM(LLMProvider):
    def validate_connection(self): return True
    def estimate_cost(self): return 0.0
    def generate_content(self, prompt):
        # Mock Gemini response for Reranker
        # Expecting JSON array of clips
        return """
        ```json
        [
            {"original_id": 0, "final_start": 0.0, "final_end": 5.0, "rank": 1, "reason": "Test Clip 1", "text": "Clip 1 Text"},
            {"original_id": 1, "final_start": 5.0, "final_end": 10.0, "rank": 2, "reason": "Test Clip 2", "text": "Clip 2 Text"}
        ]
        ```
        """
    def get_ranked_moments(self, candidates, config): return []

class TestBMADV2E2E(unittest.TestCase):
    
    def setUp(self):
        self.job_id = "test_v2_job"
        self.config = {
            "paths": {"output_dir": "test_output"},
            "settings": {
                "max_retries": 1, 
                "moment_selection": {"enabled": True}, 
                "smart_mode": {"enabled": False}, # Disable V1
                "whisper_model": "tiny",
                "smart_v2": {
                    "enabled": True,
                    "use_multiprocessing": False,
                    "asr": {"model_size": "tiny"}, # Use tiny for speed
                    "semantic_chunking": {"max_duration": 10},
                    "embedding": {"device": "cpu"},
                    "candidate_builder": {},
                    "scoring": {"weights": {"hook": 0.5, "context": 0.5, "payoff": 0}},
                    "quality": {}
                }
            },
            "downloader": {"provider": "auto"}
        }
        self.output_dir = Path("test_output") / self.job_id
        if self.output_dir.exists():
            shutil.rmtree(self.output_dir)
        self.output_dir.mkdir(parents=True)
        
        # Create Dummy Audio (Silence)
        import wave
        with wave.open(str(self.output_dir / "audio_full.wav"), 'wb') as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(16000)
            f.writeframes(b'\x00' * 16000 * 30) # 30 seconds of silence
            
        # Create Dummy Input Video (Empty file is enough for logic checks usually, or small valid mp4)
        # runner.py might fail if it tries to read metadata from mp4. 
        # We'll mock extract_audio to skip.
        (self.output_dir / "input.mp4").touch()

    def tearDown(self):
        # Cleanup
        if self.output_dir.exists():
            # shutil.rmtree(self.output_dir) # Keep for inspection
            pass

    @patch('runner.download_video')
    @patch('runner.extract_audio')
    @patch('modules.legacy.llm_provider.get_provider')
    @patch('modules.asr_streamer.ASRStreamer.transcribe_file')
    @patch('modules.embedding_engine.EmbeddingEngine.process_chunks')
    @patch('modules.multi_clip_generator.generate_multi_clips')
    @patch('modules.audio_probe.AudioProbe.analyze')
    @patch('modules.framing_analyzer.FramingAnalyzer.analyze')
    @patch('runner.SubtitleGenerator')
    @patch('runner.render')
    def test_run_job_v2(self, mock_render, mock_sub_gen, mock_framing, mock_audio_probe, mock_generate_clips, mock_process_chunks, mock_transcribe, mock_get_provider, mock_extract, mock_download):
        
        # 1. Setup Mocks
        mock_generate_clips.return_value = []
        mock_audio_probe.return_value = {'audio_spatial': False}
        mock_framing.return_value = "UNKNOWN"
        mock_render.return_value = True
        mock_sub_gen.return_value.generate.return_value = True

        mock_download.return_value = {"title": "Test Video", "uploader": "Tester"}
        mock_extract.return_value = True
        mock_get_provider.return_value = MockLLM()
        
        segments_data = [
            {"start": 0.0, "end": 5.0, "text": "This is the setup.", "avg_logprob": -0.1, "no_speech_prob": 0.1},
            {"start": 5.0, "end": 10.0, "text": "Ternyata this is the anchor hook.", "avg_logprob": -0.1, "no_speech_prob": 0.1},
            {"start": 10.0, "end": 15.0, "text": "This is the payoff.", "avg_logprob": -0.1, "no_speech_prob": 0.1},
            {"start": 15.0, "end": 20.0, "text": "Another setup here.", "avg_logprob": -0.1, "no_speech_prob": 0.1},
        ]
        
        def transcribe_side_effect(audio_path, output_jsonl, **kwargs):
            # Write to disk as expected by pipeline
            with open(output_jsonl, 'w', encoding='utf-8') as f:
                for s in segments_data:
                    f.write(json.dumps(s) + "\n")
            return segments_data

        mock_transcribe.side_effect = transcribe_side_effect
        
        # Mock Embeddings (Just pass through chunks with fake topic_id)
        def side_effect_embeddings(chunks, job_dir=None):
            for c in chunks: c['topic_id'] = 0
            return chunks
        mock_process_chunks.side_effect = side_effect_embeddings

        # 2. Run Job
        print("🚀 Running runner.run_job with V2 Config...")
        try:
            runner.run_job("http://youtube.com/watch?v=123", self.job_id, self.config)
        except Exception:
            import traceback
            traceback.print_exc()
            raise
        
        # 3. Assertions
        moments_file = self.output_dir / "moments.json"
        self.assertTrue(moments_file.exists(), "moments.json should exist")
        
        data = json.loads(moments_file.read_text(encoding='utf-8'))
        moments = data.get("moments", data) if isinstance(data, dict) else data
        
        print(f"✅ Generated {len(moments)} moments in moments.json")
        self.assertGreater(len(moments), 0, "Should have generated moments")
        self.assertIn("score", moments[0], "Moment should have score")
        self.assertEqual(moments[0]['start'], 0.0, "Start time should match mock")
        self.assertIn("candidate_title", moments[0], "Moment should include candidate_title for pre-approval payload")
        self.assertIn("niche", moments[0], "Moment should include niche metadata")
        self.assertIn("llm_signals", moments[0], "Moment should include llm_signals with stable shape")
        self.assertIsInstance(moments[0].get("llm_signals"), list)

if __name__ == '__main__':
    unittest.main()
