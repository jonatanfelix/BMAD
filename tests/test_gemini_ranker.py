import unittest
from unittest.mock import MagicMock, patch
from modules.legacy.gemini_ranker import GeminiRanker

class TestGeminiRanker(unittest.TestCase):
    def setUp(self):
        self.config = {
            'enabled': True,
            'model': 'gemini-1.5-flash',
            'retry_count': 1
        }
        self.api_key = "dummy_key"
        self.ranker = GeminiRanker(self.config, self.api_key)
        self.mock_model = MagicMock()
        self.ranker.model = self.mock_model

    def test_build_prompt(self):
        candidates = [{'start': 0, 'end': 30, 'combined_score': 0.9}]
        meta = {'title': 'Test Video'}
        prompt = self.ranker.build_prompt(candidates, meta)
        
        self.assertIn("Title: Test Video", prompt)
        self.assertIn("ID 0", prompt)
        self.assertIn("viral-worthy", prompt)

    def test_fallback(self):
        candidates = [{'start': 0, 'end': 30, 'combined_score': 0.9}]
        results = self.ranker.fallback_local_ranking(candidates)
        
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['viral_score'], 0.9)
        self.assertIn("Fallback", results[0]['reason'])

    def test_rank_success(self):
        # Mock API response
        mock_response = MagicMock()
        # Return valid JSON text
        mock_response.text = '{"selected_moments": [{"original_id": 0, "viral_score": 0.95, "reason": "Hooks"}]}'
        self.mock_model.generate_content.return_value = mock_response
        
        candidates = [{'start': 0, 'end': 30, 'combined_score': 0.8}]
        meta = {}
        
        moments, method = self.ranker.rank(candidates, meta)
        
        self.assertEqual(method, "gemini")
        self.assertEqual(len(moments), 1)
        self.assertEqual(moments[0]['viral_score'], 0.95)

    def test_rank_retry_failure(self):
        # Mock Always Raise (side_effect)
        self.mock_model.generate_content.side_effect = Exception("API Error")
        
        candidates = [{'start': 0, 'end': 30, 'combined_score': 0.8}]
        meta = {}
        
        # Should return fallback
        moments, method = self.ranker.rank(candidates, meta)
        
        self.assertEqual(method, "fallback")
        self.assertEqual(self.mock_model.generate_content.call_count, 2) # 1 initial + 1 retry

if __name__ == '__main__':
    unittest.main()
