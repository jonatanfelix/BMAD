import unittest
from unittest.mock import MagicMock, patch
from modules.moment_selector import LocalPreFilter

class TestLocalPreFilter(unittest.TestCase):
    def setUp(self):
        self.config = {
            'segment_length_sec': 30,
            'loudness_weight': 0.4,
            'density_weight': 0.6,
            'max_candidates': 15
        }
        self.selector = LocalPreFilter(self.config)

    def test_analyze_density(self):
        # 60s total, 30s segments.
        # Seg 1: 5 words -> 10 WPM
        # Seg 2: 60 words -> 120 WPM
        words = []
        # Seg 1
        for i in range(5):
            words.append({'word': 'a', 'start': i, 'end': i+0.5})
        # Seg 2
        for i in range(60):
            words.append({'word': 'b', 'start': 30+i*0.4, 'end': 30+i*0.4+0.3})
            
        stats = self.selector.analyze_density(words, 60.0)
        
        self.assertEqual(len(stats), 2)
        self.assertEqual(stats[0]['word_count'], 5)
        self.assertEqual(stats[1]['word_count'], 60)
        self.assertLess(stats[0]['score'], stats[1]['score'])

    def test_combine_scores(self):
        loudness = [0.5, 1.0] # Seg 1 Quiet, Seg 2 Loud
        density = [
            {'start': 0, 'end': 30, 'score': 0.5, 'wpm': 50, 'word_count': 25},
            {'start': 30, 'end': 60, 'score': 1.0, 'wpm': 100, 'word_count': 50}
        ]
        
        candidates = self.selector.combine_scores(loudness, density)
        
        self.assertEqual(len(candidates), 2)
        # Weight 0.4*L + 0.6*D
        # C1: 0.4*0.5 + 0.6*0.5 = 0.2 + 0.3 = 0.5
        # C2: 0.4*1.0 + 0.6*1.0 = 0.4 + 0.6 = 1.0
        
        self.assertEqual(candidates[0]['rank'], 1) # Highest score first
        self.assertAlmostEqual(candidates[0]['combined_score'], 1.0)
        self.assertEqual(candidates[1]['rank'], 2)
        self.assertAlmostEqual(candidates[1]['combined_score'], 0.5)

    @patch('modules.moment_selector.LocalPreFilter.analyze_loudness')
    def test_prefilter_flow(self, mock_loudness):
        # Mock loudness return 10 segments of 0.8
        mock_loudness.return_value = [0.8] * 10
        
        words = [{'word': 'test', 'start': 5, 'end': 6}]
        
        # Run
        candidates = self.selector.prefilter("dummy.wav", words)
        
        self.assertEqual(len(candidates), 10)
        self.assertEqual(candidates[0]['loudness_score'], 0.8)
        self.assertTrue('transcript_preview' in candidates[0])

if __name__ == '__main__':
    unittest.main()
