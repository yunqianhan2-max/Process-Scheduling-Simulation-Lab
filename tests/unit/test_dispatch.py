import unittest

from b_sched import choose_weighted


class ChooseWeightedTests(unittest.TestCase):
    def test_empty_ready_queue_has_no_decision(self):
        self.assertIsNone(choose_weighted([], {"weight": 0.6}))

    def test_single_candidate_is_selected(self):
        result = choose_weighted(
            [
                {
                    "id": "only",
                    "urgent": 0,
                    "readySince": 3,
                    "readyTotal": 2,
                    "readyStreak": 2,
                }
            ],
            {"weight": 0.6},
        )

        self.assertEqual(result["selected"], "only")
        self.assertEqual(result["reason"], "highestScore")

    def test_returns_a1_decision_with_scores_and_parts(self):
        result = choose_weighted(
            [
                {
                    "id": "B",
                    "urgent": 0,
                    "readySince": 1,
                    "readyTotal": 1,
                    "readyStreak": 1,
                },
                {
                    "id": "A",
                    "urgent": 1,
                    "readySince": 2,
                    "readyTotal": 0,
                    "readyStreak": 0,
                },
            ],
            {"weight": 0.6},
        )

        self.assertEqual(result["selected"], "A")
        self.assertEqual(result["reason"], "highestScore")
        self.assertEqual(result["scores"], {"B": 0.1, "A": 0.6})
        self.assertEqual(
            result["parts"],
            {
                "B": {"urgent": 0.0, "wait": 0.1},
                "A": {"urgent": 0.6, "wait": 0.0},
            },
        )
        self.assertEqual(result["protectedIds"], [])

    def test_w_point_one_dispatch_matches_a1_classroom_case(self):
        result = choose_weighted(
            [
                {
                    "id": "B",
                    "urgent": 0,
                    "readySince": 1,
                    "readyTotal": 1,
                    "readyStreak": 1,
                },
                {
                    "id": "A",
                    "urgent": 1,
                    "readySince": 2,
                    "readyTotal": 0,
                    "readyStreak": 0,
                },
            ],
            {"weight": 0.1},
        )

        self.assertEqual(result["selected"], "B")
        self.assertEqual(result["reason"], "highestScore")
        self.assertEqual(result["scores"], {"B": 0.225, "A": 0.1})

    def test_protection_overrides_a_higher_normal_score(self):
        result = choose_weighted(
            [
                {
                    "id": "urgent",
                    "urgent": 1,
                    "readySince": 4,
                    "readyTotal": 0,
                    "readyStreak": 0,
                },
                {
                    "id": "waiting",
                    "urgent": 0,
                    "readySince": 1,
                    "readyTotal": 1,
                    "readyStreak": 8,
                },
            ],
            {"weight": 1.0},
        )

        self.assertEqual(result["selected"], "waiting")
        self.assertEqual(result["reason"], "protection")
        self.assertEqual(result["protectedIds"], ["waiting"])
        self.assertEqual(result["scores"]["urgent"], 1.0)

    def test_wakeup_uses_cumulative_wait_for_score_but_not_protection(self):
        result = choose_weighted(
            [
                {
                    "id": "wake",
                    "urgent": 0,
                    "readySince": 12,
                    "readyTotal": 100,
                    "readyStreak": 0,
                }
            ],
            {"weight": 0.6},
        )

        self.assertEqual(result["reason"], "highestScore")
        self.assertEqual(result["protectedIds"], [])
        self.assertAlmostEqual(result["scores"]["wake"], 0.4)


if __name__ == "__main__":
    unittest.main()
