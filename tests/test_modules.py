
import unittest
import shutil
from pathlib import Path
import logging
import sys
import os

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

from modules.downloader_v2 import download_video
from modules.framing_analyzer import FramingAnalyzer
from modules.legacy.transcriber import transcribe_audio
from modules.subtitle_generator import SubtitleGenerator
from modules.renderer import render
from modules.utils import setup_logger

# Config
FIXTURES_DIR = Path(__file__).parent / "fixtures"
OUTPUT_DIR = Path(__file__).parent / "output"
DUAL_VIDEO = FIXTURES_DIR / "podcast_2person.mp4"
SINGLE_VIDEO = FIXTURES_DIR / "motivasi_1person.mp4"
MODEL_PATH = Path("models/face_detection_yunet_2023mar.onnx")

class TestBMADModules(unittest.TestCase):
    
    @classmethod
    def setUpClass(cls):
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(level=logging.INFO)
        cls.logger = logging.getLogger("TestRunner")

    def test_01_framing_dual(self):
        """T3: Verify PODCAST_DUAL detection"""
        if not DUAL_VIDEO.exists():
            self.skipTest("podcast_2person.mp4 missing")

        if str(os.environ.get("BMAD_RUN_INTEGRATION", "")).lower() not in ("1", "true", "yes"):
            self.skipTest("Integration test disabled (set BMAD_RUN_INTEGRATION=1 to run)")
            
        analyzer = FramingAnalyzer(MODEL_PATH)
        # Fast sample for test
        result = analyzer.analyze(DUAL_VIDEO, sampling_rate=0.5) 
        self.logger.info(f"Dual Video Result: {result}")
        self.assertEqual(result, "PODCAST_DUAL")

    def test_02_framing_single(self):
        """T4: Verify SINGLE_CENTER detection"""
        if not SINGLE_VIDEO.exists():
            self.skipTest("motivasi_1person.mp4 missing")

        if str(os.environ.get("BMAD_RUN_INTEGRATION", "")).lower() not in ("1", "true", "yes"):
            self.skipTest("Integration test disabled (set BMAD_RUN_INTEGRATION=1 to run)")
            
        analyzer = FramingAnalyzer(MODEL_PATH)
        result = analyzer.analyze(SINGLE_VIDEO, sampling_rate=0.5)
        self.logger.info(f"Single Video Result: {result}")
        self.assertEqual(result, "SINGLE_CENTER")

    def test_03_transcribe_and_subs(self):
        """T5 & T6: Transcribe and Generate ASS"""
        if not SINGLE_VIDEO.exists():
            self.skipTest("motivasi_1person.mp4")

        if str(os.environ.get("BMAD_RUN_INTEGRATION", "")).lower() not in ("1", "true", "yes"):
            self.skipTest("Integration test disabled (set BMAD_RUN_INTEGRATION=1 to run)")
            
        # 1. Extract audio (implicitly tested by transcriber if it accepted video? No, separate step usually)
        # But our transcriber takes audio path. Let's use audio_extractor first.
        from modules.audio_extractor import extract_audio
        audio_path = OUTPUT_DIR / "test_audio.wav"
        extract_audio(SINGLE_VIDEO, audio_path)
        self.assertTrue(audio_path.exists())
        
        # 2. Transcribe
        json_path = OUTPUT_DIR / "test_transcription.json"
        transcribe_audio(audio_path, model_size="small", output_json=json_path) # cuda check
        self.assertTrue(json_path.exists())
        
        # 3. Gen Subs
        ass_path = OUTPUT_DIR / "test.ass"
        generator = SubtitleGenerator({})
        success = generator.generate(json_path, ass_path)
        self.assertTrue(success)
        self.assertTrue(ass_path.exists())

    def test_04_render_dual(self):
        """T8: Render Dual Stack"""
        if not DUAL_VIDEO.exists():
            self.skipTest("Missing fixture")

        if str(os.environ.get("BMAD_RUN_INTEGRATION", "")).lower() not in ("1", "true", "yes"):
            self.skipTest("Integration test disabled (set BMAD_RUN_INTEGRATION=1 to run)")
            
        output_mp4 = OUTPUT_DIR / "test_dual_render.mp4"
        # We use a dummy ASS file or None if previous test skipped
        ass_path = OUTPUT_DIR / "test.ass"
        if not ass_path.exists():
            ass_path = None # Render without subs if missing
            
        success = render(DUAL_VIDEO, output_mp4, ass_path, "PODCAST_DUAL")
        self.assertTrue(success)
        self.assertTrue(output_mp4.exists())

if __name__ == '__main__':
    unittest.main()
