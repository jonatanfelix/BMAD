import unittest


class TestLocalPreFilter(unittest.TestCase):
    def setUp(self):
        from modules.legacy.moment_selector import LocalPreFilter

        self.selector = LocalPreFilter(
            {
                "segment_length_sec": 30,
                "loudness_weight": 0.3,
                "density_weight": 0.3,
                "pause_coherence_weight": 0.25,
                "pace_variance_weight": 0.15,
                "max_candidates": 10,
            }
        )

    def test_analyze_density_returns_segment_scores(self):
        # 60s total, 30s segments.
        # Seg1 has 5 words, Seg2 has 60 words.
        words = []
        for i in range(5):
            words.append({"word": "a", "start": float(i), "end": float(i) + 0.5})
        for i in range(60):
            words.append({"word": "b", "start": 30.0 + i * 0.4, "end": 30.0 + i * 0.4 + 0.3})

        scores = self.selector.analyze_density(words, 60.0)
        assert len(scores) == 2
        assert scores[1] > scores[0]

    def test_combine_scores_accepts_all_components(self):
        loudness = [0.5, 1.0]
        density = [0.5, 1.0]
        pause = [0.7, 0.6]
        pace = [0.4, 0.8]

        candidates = self.selector.combine_scores(loudness, density, pause, pace)
        assert isinstance(candidates, list)
        assert len(candidates) == 2
        assert "score" in candidates[0]
