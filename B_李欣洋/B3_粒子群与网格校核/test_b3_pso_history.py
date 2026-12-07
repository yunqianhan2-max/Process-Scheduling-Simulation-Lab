import unittest

from .pso_search import CONFIG, SEEDS, run_seed


class PSORunHistoryTests(unittest.TestCase):
    def test_every_population_records_cost_counts_and_elapsed_time(self):
        result = run_seed(SEEDS[0])
        history = result["history"]
        self.assertEqual(len(history), CONFIG.update_rounds + 1)
        previous_elapsed = 0.0
        for index, row in enumerate(history):
            self.assertEqual(row["iteration"], index)
            self.assertEqual(
                row["round_counts"],
                {"weight_evaluations": 12, "scenario_simulations": 48},
            )
            self.assertEqual(
                row["cumulative_counts"],
                {
                    "weight_evaluations": (index + 1) * 12,
                    "scenario_simulations": (index + 1) * 48,
                },
            )
            self.assertGreater(row["round_elapsed_seconds"], 0)
            self.assertGreater(row["cumulative_elapsed_seconds"], previous_elapsed)
            self.assertIn("mean_J", row["global_best"])
            previous_elapsed = row["cumulative_elapsed_seconds"]
        self.assertEqual(result["counts"]["weight_evaluations"], 252)
        self.assertEqual(result["counts"]["scenario_simulations"], 1008)


if __name__ == "__main__":
    unittest.main()
