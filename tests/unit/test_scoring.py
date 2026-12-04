import unittest

from b_sched import score_candidate


class ScoreCandidateTests(unittest.TestCase):
    def test_workbench_t2_examples(self):
        self.assertAlmostEqual(score_candidate(1, 0, 0.6), 0.60)
        self.assertAlmostEqual(score_candidate(0, 1, 0.6), 0.10)
        self.assertAlmostEqual(score_candidate(1, 0, 0.1), 0.10)
        self.assertAlmostEqual(score_candidate(0, 1, 0.1), 0.225)

    def test_wait_contribution_increases_until_reference(self):
        self.assertAlmostEqual(score_candidate(0, 1, 0.6), 0.10)
        self.assertAlmostEqual(score_candidate(0, 3, 0.6), 0.30)
        self.assertAlmostEqual(score_candidate(0, 4, 0.6), 0.40)


if __name__ == "__main__":
    unittest.main()
