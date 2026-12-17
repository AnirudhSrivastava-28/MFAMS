import math
import random
import unittest

from lob_sim.estimation import (
    UnidentifiableFitError,
    estimate_fill_curve,
    estimate_sigma,
)
from lob_sim.model import poisson_count


class EstimationTests(unittest.TestCase):
    def test_fill_curve_recovers_known_poisson_parameters(self):
        rng = random.Random(901)
        observations = []
        for distance in (0.0, 0.5, 1.0, 1.5, 2.0):
            exposure = 300.0
            count = poisson_count(
                rng, exposure * 140.0 * math.exp(-1.5 * distance)
            )
            observations.append((distance, exposure, count))
        estimate = estimate_fill_curve(observations)
        self.assertAlmostEqual(estimate.A.value, 140.0, delta=12.0)
        self.assertAlmostEqual(estimate.k.value, 1.5, delta=0.15)
        self.assertLess(estimate.A.lower_95, 140.0)
        self.assertGreater(estimate.A.upper_95, 140.0)

    def test_sigma_estimator_uses_centered_past_returns(self):
        rng = random.Random(22)
        sigma = 2.0
        dt = 0.005
        returns = [0.3 * dt + sigma * math.sqrt(dt) * rng.gauss(0, 1) for _ in range(20000)]
        estimate = estimate_sigma(returns, dt)
        self.assertAlmostEqual(estimate.value, sigma, delta=0.06)
        self.assertEqual(estimate.observations, 20000)

    def test_fill_fit_rejects_insufficient_or_invalid_data(self):
        with self.assertRaises(ValueError):
            estimate_fill_curve([(1.0, 1.0, 1), (1.0, 2.0, 1)])
        with self.assertRaises(ValueError):
            estimate_fill_curve([(0.0, 1.0, 0), (1.0, 1.0, 0)])
        with self.assertRaises(UnidentifiableFitError):
            estimate_fill_curve([(0.0, 1.0, 1), (1.0, 1.0, 0)])


if __name__ == "__main__":
    unittest.main()
