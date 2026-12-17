import math
import unittest

from lob_sim.model import (
    ASParameters,
    average_total_spread,
    reservation_price,
    simulate_ideal,
    total_spread,
)


class IdealModelTests(unittest.TestCase):
    def test_reservation_and_spread_match_stated_equations(self):
        p = ASParameters(sigma=2, gamma=0.1, k=1.5, A=140)
        self.assertAlmostEqual(reservation_price(100, 3, p, 0.5), 99.4)
        expected = 0.1 * 4 * 0.5 + 20 * math.log1p(0.1 / 1.5)
        self.assertAlmostEqual(total_spread(p, 0.5), expected)
        self.assertAlmostEqual(
            average_total_spread(p, 1.0),
            0.1 * 4 / 2 + 20 * math.log1p(0.1 / 1.5),
        )

    def test_ideal_run_is_seed_reproducible(self):
        args = dict(strategy="avellaneda_stoikov", seed=17)
        self.assertEqual(simulate_ideal(**args), simulate_ideal(**args))

    def test_symmetric_and_inventory_skew_are_distinct(self):
        p = ASParameters()
        self.assertNotEqual(
            reservation_price(100, 2, p, 1), 100
        )
        result = simulate_ideal(strategy="symmetric", seed=5)
        self.assertEqual(result.strategy, "symmetric")
        self.assertGreater(result.fills, 0)


if __name__ == "__main__":
    unittest.main()
