import unittest
from fractions import Fraction

from .pso_core import PSOConfig, Particle, record_evaluation, update_particle


class FixedRandom:
    def random(self):
        return 0.0


class PSOBoundaryTests(unittest.TestCase):
    def test_position_below_zero_is_clamped_and_velocity_cleared(self):
        particle = Particle(index=0, position=0.1, velocity=-0.2, best_position=0.1)

        moved = update_particle(particle, 0.1, FixedRandom(), PSOConfig())

        self.assertEqual(moved.position, 0.0)
        self.assertEqual(moved.velocity, 0.0)

    def test_position_above_one_is_clamped_and_velocity_cleared(self):
        particle = Particle(index=0, position=0.9, velocity=0.2, best_position=0.9)

        moved = update_particle(particle, 0.9, FixedRandom(), PSOConfig())

        self.assertEqual(moved.position, 1.0)
        self.assertEqual(moved.velocity, 0.0)

    def test_invalid_pso_coefficients_are_rejected(self):
        for config in (
            PSOConfig(particle_count=0),
            PSOConfig(update_rounds=0),
            PSOConfig(inertia=-0.1),
            PSOConfig(position_min=1.0, position_max=1.0),
        ):
            with self.subTest(config=config), self.assertRaises(ValueError):
                config.validate()

    def test_personal_best_rejects_non_fraction_or_negative_cost(self):
        particle = Particle(index=0, position=0.5, velocity=0.0)
        for value in (-1, 1.0):
            with self.subTest(value=value), self.assertRaises(ValueError):
                record_evaluation(particle, value)


if __name__ == "__main__":
    unittest.main()
