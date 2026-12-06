import math
import unittest

from b_sched import score_candidate


class ScoreCandidateBoundaryTests(unittest.TestCase):
    def test_weight_endpoints(self):
        self.assertEqual(score_candidate(0, 0, 0), 0.0)
        self.assertEqual(score_candidate(1, 0, 1), 1.0)
        self.assertEqual(score_candidate(0, 4, 0), 1.0)

    def test_wait_is_capped_at_four_ticks(self):
        self.assertAlmostEqual(score_candidate(0, 4, 0.6), 0.4)
        self.assertAlmostEqual(score_candidate(0, 100, 0.6), 0.4)

    def test_invalid_urgency_is_rejected(self):
        for value in (-1, 2, 0.5, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                score_candidate(value, 0, 0.6)

    def test_invalid_wait_is_rejected(self):
        for value in (-1, 1.5, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                score_candidate(0, value, 0.6)

    def test_invalid_weight_is_rejected(self):
        for value in (-0.01, 1.01, math.nan, math.inf, -math.inf, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                score_candidate(0, 0, value)


if __name__ == "__main__":
    unittest.main()
