import unittest
import sys
import json
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))
from modules.subtitle_generator import SubtitleGenerator

class TestSubtitleGen(unittest.TestCase):
    def setUp(self):
        self.config = {
            "settings": {
                "subtitle_generation": {
                    "enabled": True,
                    "words_per_phrase": 3,
                    "rendering": {
                        "style": "simple",
                        "colorful": {"palette": "rainbow"},
                        "karaoke": {}
                    }
                }
            }
        }
        self.words = [
            {"word": "Hello", "start": 0.0, "end": 0.5},
            {"word": "world", "start": 0.5, "end": 1.0},
            {"word": "this", "start": 1.0, "end": 1.5},
            {"word": "is", "start": 1.5, "end": 2.0},
            {"word": "a", "start": 2.0, "end": 2.5},
            {"word": "test.", "start": 2.5, "end": 3.0}
        ]

    def test_grouping_logic(self):
        # Config 3 words per phrase
        gen = SubtitleGenerator(self.config)
        phrases = gen._group_words_into_phrases(self.words)
        
        # Expected:
        # 1. "Hello world this" (3 words)
        # 2. "is a test." (3 words)
        self.assertEqual(len(phrases), 2)
        self.assertEqual(phrases[0]['text'], "Hello world this")
        self.assertEqual(phrases[1]['text'], "is a test.")
    
    def test_punctuation_split(self):
        words = [
            {"word": "Hi.", "start": 0, "end": 0.5},
            {"word": "Next", "start": 0.5, "end": 1.0}
        ]
        gen = SubtitleGenerator(self.config)
        phrases = gen._group_words_into_phrases(words)
        self.assertEqual(len(phrases), 2) # Should break after "Hi."
        self.assertEqual(phrases[0]['text'], "Hi.")

    def test_colorful_style(self):
        self.config['settings']['subtitle_generation']['rendering']['style'] = "colorful"
        gen = SubtitleGenerator(self.config)
        phrases = gen._group_words_into_phrases(self.words[:2]) # "Hello world"
        
        ass_content = gen._generate_ass_content(phrases)
        self.assertIn("{\\c&H", ass_content) # Check for color tags
        
    def test_karaoke_style(self):
        self.config['settings']['subtitle_generation']['rendering']['style'] = "karaoke"
        gen = SubtitleGenerator(self.config)
        phrases = gen._group_words_into_phrases(self.words[:2])
        
        ass_content = gen._generate_ass_content(phrases)
        self.assertIn("{\\k", ass_content) # Check for karaoke tags

if __name__ == '__main__':
    unittest.main()
