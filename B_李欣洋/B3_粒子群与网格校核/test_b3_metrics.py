import unittest
from fractions import Fraction

from .metrics import evaluate_scene


class EvaluateSceneTests(unittest.TestCase):
    def test_workbench_objective_uses_all_three_components(self):
        case = {
            "id": "C_AB",
            "processes": [
                {"pid": "A", "urgency": 1},
                {"pid": "B", "urgency": 0},
            ],
        }
        engine_metrics = [
            {"id": "A", "response": 0, "turnaround": 6, "maxReadyStreak": 0, "finish": 6},
            {"id": "B", "response": 5, "turnaround": 6, "maxReadyStreak": 5, "finish": 7},
        ]

        result = evaluate_scene(case, engine_metrics)

        self.assertEqual(result["urgent_average_response"], Fraction(0, 1))
        self.assertEqual(result["all_average_turnaround"], Fraction(6, 1))
        self.assertEqual(result["normal_max_continuous_wait"], 5)
        self.assertEqual(result["J"], Fraction(14, 5))

    def test_every_case_must_contain_both_classes(self):
        case = {"id": "bad", "processes": [{"pid": "A", "urgency": 1}]}
        metric = [{"id": "A", "response": 0, "turnaround": 1, "maxReadyStreak": 0, "finish": 1}]
        with self.assertRaises(ValueError):
            evaluate_scene(case, metric)

    def test_metrics_must_match_input_process_ids(self):
        case = {
            "id": "bad",
            "processes": [{"pid": "A", "urgency": 1}, {"pid": "B", "urgency": 0}],
        }
        metric = [{"id": "A", "response": 0, "turnaround": 1, "maxReadyStreak": 0, "finish": 1}]
        with self.assertRaises(ValueError):
            evaluate_scene(case, metric)


if __name__ == "__main__":
    unittest.main()
