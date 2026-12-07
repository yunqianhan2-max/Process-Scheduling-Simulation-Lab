import random
import unittest
from fractions import Fraction

from .pso_core import (
    PSOConfig,
    Particle,
    best_particle,
    expected_evaluations,
    initialize_swarm,
    record_evaluation,
    update_particle,
)


class FixedRandom:
    def __init__(self, values):
        self._values = iter(values)

    def random(self):
        return next(self._values)


class PSOCoreTests(unittest.TestCase):
    def test_initial_swarm_repeats_for_the_same_seed(self):
        config = PSOConfig()
        first = initialize_swarm(random.Random(20261211), config)
        second = initialize_swarm(random.Random(20261211), config)

        self.assertEqual(first, second)
        self.assertEqual(len(first), 12)
        self.assertTrue(all(0 <= particle.position <= 1 for particle in first))
        self.assertTrue(all(-0.2 <= particle.velocity <= 0.2 for particle in first))

    def test_initial_population_plus_twenty_updates_is_252_evaluations(self):
        self.assertEqual(expected_evaluations(PSOConfig()), 252)

    def test_velocity_uses_inertia_personal_and_global_terms(self):
        config = PSOConfig()
        particle = Particle(index=0, position=0.5, velocity=0.1, best_position=0.2)

        moved = update_particle(particle, 1.0, FixedRandom([0.5, 0.25]), config)

        self.assertAlmostEqual(moved.velocity, 0.0325)
        self.assertAlmostEqual(moved.position, 0.5325)

    def test_equal_cost_updates_personal_best_only_for_smaller_weight(self):
        particle = Particle(index=0, position=0.6, velocity=0.0)
        particle = record_evaluation(particle, Fraction(5, 1))
        moved = Particle(index=0, position=0.4, velocity=0.0, best_position=0.6, best_cost=Fraction(5, 1))

        updated = record_evaluation(moved, Fraction(5, 1))

        self.assertEqual(updated.best_position, 0.4)
        self.assertEqual(best_particle([updated]), updated)


if __name__ == "__main__":
    unittest.main()
