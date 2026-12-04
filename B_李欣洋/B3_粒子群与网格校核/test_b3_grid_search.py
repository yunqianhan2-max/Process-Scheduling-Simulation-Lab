import unittest
from decimal import Decimal

from .grid_search import grid_weights


class GridWeightsTests(unittest.TestCase):
    def test_grid_has_twenty_one_points_including_endpoints(self):
        weights = grid_weights()

        self.assertEqual(len(weights), 21)
        self.assertEqual(weights[0], Decimal("0"))
        self.assertEqual(weights[-1], Decimal("1.00"))

    def test_adjacent_points_are_exactly_five_hundredths_apart(self):
        weights = grid_weights()

        self.assertTrue(all(b - a == Decimal("0.05") for a, b in zip(weights, weights[1:])))


if __name__ == "__main__":
    unittest.main()
