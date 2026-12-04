import unittest

from b_sched import choose_weighted


def candidate(process_id, *, urgent=0, ready_since=0, ready_total=0, ready_streak=0):
    return {
        "id": process_id,
        "urgent": urgent,
        "readySince": ready_since,
        "readyTotal": ready_total,
        "readyStreak": ready_streak,
    }


class ChooseWeightedBoundaryTests(unittest.TestCase):
    def test_protection_threshold_is_exactly_eight_ticks(self):
        seven = choose_weighted(
            [candidate("urgent", urgent=1), candidate("normal", ready_streak=7)],
            {"weight": 1.0},
        )
        eight = choose_weighted(
            [candidate("urgent", urgent=1), candidate("normal", ready_streak=8)],
            {"weight": 1.0},
        )

        self.assertEqual(seven["selected"], "urgent")
        self.assertEqual(seven["protectedIds"], [])
        self.assertEqual(eight["selected"], "normal")
        self.assertEqual(eight["protectedIds"], ["normal"])

    def test_protection_prevents_starvation_during_continuous_urgent_arrivals(self):
        before_threshold = choose_weighted(
            [candidate("normal", ready_since=0, ready_total=7, ready_streak=7),
             candidate("urgent-0", urgent=1, ready_since=4)],
            {"weight": 1.0},
        )
        at_threshold = choose_weighted(
            [candidate("normal", ready_since=0, ready_total=8, ready_streak=8),
             candidate("urgent-0", urgent=1, ready_since=4),
             candidate("urgent-1", urgent=1, ready_since=8)],
            {"weight": 1.0},
        )
        after_threshold = choose_weighted(
            [candidate("normal", ready_since=0, ready_total=9, ready_streak=9),
             candidate("urgent-0", urgent=1, ready_since=4),
             candidate("urgent-1", urgent=1, ready_since=8),
             candidate("urgent-2", urgent=1, ready_since=9)],
            {"weight": 1.0},
        )

        self.assertEqual(before_threshold["selected"], "urgent-0")
        self.assertEqual(before_threshold["reason"], "highestScore")
        self.assertEqual(at_threshold["selected"], "normal")
        self.assertEqual(at_threshold["reason"], "protection")
        self.assertEqual(after_threshold["selected"], "normal")
        self.assertEqual(after_threshold["protectedIds"], ["normal"])

    def test_longest_protected_wait_wins_then_enqueue_time_then_id(self):
        result = choose_weighted(
            [
                candidate("z", ready_since=5, ready_streak=9),
                candidate("b", ready_since=1, ready_streak=9),
                candidate("a", ready_since=1, ready_streak=9),
                candidate("q", ready_since=0, ready_streak=8),
            ],
            {"weight": 0.6},
        )

        self.assertEqual(result["selected"], "a")
        self.assertEqual(result["reason"], "protection")
        self.assertEqual(result["protectedIds"], ["z", "b", "a", "q"])

    def test_score_tie_uses_enqueue_time_then_case_sensitive_id_order(self):
        result = choose_weighted(
            [
                candidate("z", ready_since=4, ready_total=2),
                candidate("a", ready_since=4, ready_total=2),
                candidate("A", ready_since=4, ready_total=2),
                candidate("0", ready_since=3, ready_total=2),
            ],
            {"weight": 0.6},
        )

        self.assertEqual(result["selected"], "0")

        same_enqueue_time = choose_weighted(
            [candidate("a", ready_since=4), candidate("A", ready_since=4)],
            {"weight": 0.6},
        )
        self.assertEqual(same_enqueue_time["selected"], "A")

    def test_protection_can_be_disabled_for_mechanism_comparison(self):
        result = choose_weighted(
            [candidate("normal", ready_since=0, ready_streak=9), candidate("urgent", urgent=1)],
            {"weight": 1.0, "protection": False},
        )

        self.assertEqual(result["selected"], "urgent")
        self.assertEqual(result["reason"], "highestScore")
        self.assertEqual(result["protectedIds"], [])

    def test_invalid_candidates_are_rejected(self):
        invalid_sets = [
            [candidate(7)],
            [candidate("")],
            [candidate("dup"), candidate("dup")],
            [{"id": "missing", "urgent": 0}],
            [candidate("bad-urgent", urgent=True)],
            [candidate("bad-ready", ready_total=-1)],
            [candidate("bad-streak", ready_streak=1.5)],
            [candidate("bad-enqueue", ready_since=True)],
        ]
        for candidates in invalid_sets:
            with self.subTest(candidates=candidates), self.assertRaises(ValueError):
                choose_weighted(candidates, {"weight": 0.6})

    def test_invalid_config_is_rejected_for_nonempty_queue(self):
        with self.assertRaises(ValueError):
            choose_weighted([candidate("A")], {})
        with self.assertRaises(ValueError):
            choose_weighted([candidate("A")], {"weight": 0.6, "protection": 0})


if __name__ == "__main__":
    unittest.main()
