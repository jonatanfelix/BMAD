import unittest
from pathlib import Path
import logging
import sys
import yaml

sys.path.append(str(Path(__file__).parent.parent))

from modules.audio_probe import AudioProbe
from modules.decision import DecisionEngine
from modules.renderer import render

class TestV1_1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        logging.basicConfig(level=logging.INFO)
        cls.fixtures_dir = Path("tests/fixtures")
        cls.output_dir = Path("tests/output")
        cls.output_dir.mkdir(exist_ok=True)
        
        # Load real config for testing default thresholds
        cls.config = yaml.safe_load(Path("config/app_config.yaml").read_text())
        
        # Override probe duration for speed in tests
        # Override probe duration for speed in tests
        cls.config["settings"]["audio_spatial_probe"]["probe_seconds"] = 10 
        cls.config["settings"]["audio_spatial_probe"]["probe_offset_sec"] = 0

    def test_audio_probe_dual(self):
        """Test Probe on Podcast (Should likely be spatial or mono depending on file)"""
        # Note: The podcast_2person.mp4 downloaded from YouTube might be mono mixed or stereo.
        # We check the RESULT, even if it's False, just to ensure it runs without crash.
        probe = AudioProbe(self.config)
        res = probe.analyze(self.fixtures_dir / "podcast_2person.mp4")
        print(f"\nPodcast Probe: {res}")
        self.assertIn("audio_spatial", res)
        self.assertIn("confidence", res)

    def test_decision_logic_fit_blur(self):
        """Test Fallback Logic"""
        engine = DecisionEngine(self.config)
        # Mock Mono Input
        audio_res = {'audio_spatial': False, 'dominant_side': 'none', 'confidence': 0.0}
        mode = engine.decide(audio_res)
        self.assertEqual(mode, "FIT_BLUR")

    def test_decision_logic_spatial(self):
        """Test Spatial Logic"""
        engine = DecisionEngine(self.config)
        # Mock Strong Left Signal
        audio_res = {'audio_spatial': True, 'dominant_side': 'left', 'confidence': 0.9}
        mode = engine.decide(audio_res)
        self.assertEqual(mode, "CROP_LEFT")

    def test_render_fit_blur(self):
        """Test New Renderer Mode FIT_BLUR"""
        # Reuse fixture
        input_v = self.fixtures_dir / "motivasi_1person.mp4"
        output_v = self.output_dir / "test_fit_blur.mp4"
        if output_v.exists(): output_v.unlink()
        
        # Render without subs for speed
        success = render(input_v, output_v, None, "FIT_BLUR")
        self.assertTrue(success)
        self.assertTrue(output_v.exists())

if __name__ == '__main__':
    unittest.main()
