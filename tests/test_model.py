import math
import unittest

from mfams.estimation import FillObservation, estimate_sigma, fit_fill_curve
from mfams.simulation import (
    SimConfig,
    _poisson,
    reservation_price,
    simulate_full_book,
    simulate_idealized,
    total_spread,
)


class ModelTests(unittest.TestCase):
    def test_avellaneda_stoikov_formulas(self):
        config = SimConfig()
        expected_reservation = 100 - 2 * 0.1 * 2**2 * (1 - 0.25)
        self.assertAlmostEqual(reservation_price(100, 2, config, 0.25), expected_reservation)
        expected_spread = 0.1 * 2**2 * (1 - 0.25) + (2 / 0.1) * math.log1p(0.1 / 1.5)
        self.assertAlmostEqual(total_spread(config, 0.25), expected_spread)

    def test_fill_curve_recovers_synthetic_parameters(self):
        observations = [
            FillObservation(distance, 5000, round(5000 * 140 * math.exp(-1.5 * distance)))
            for distance in (0.1, 0.4, 0.7, 1.0, 1.3)
        ]
        fit = fit_fill_curve(observations)
        self.assertTrue(fit.converged)
        self.assertAlmostEqual(fit.A.value, 140, delta=0.1)
        self.assertAlmostEqual(fit.k.value, 1.5, delta=0.01)
        self.assertGreater(fit.A.standard_error, 0)
        self.assertGreater(fit.k.standard_error, 0)

    def test_estimators_recover_parameters_from_idealized_runs(self):
        config = SimConfig()
        observations = []
        returns = []
        for seed in (91001, 91002, 91003, 91004):
            run = simulate_idealized(config, seed)
            observations.extend(run.observations)
            returns.extend(
                after - before for before, after in zip(run.mid_prices, run.mid_prices[1:])
            )
        fill_fit = fit_fill_curve(observations)
        sigma_fit = estimate_sigma(returns, config.dt)
        self.assertTrue(fill_fit.A.ci95[0] <= config.A <= fill_fit.A.ci95[1])
        self.assertTrue(fill_fit.k.ci95[0] <= config.k <= fill_fit.k.ci95[1])
        self.assertTrue(sigma_fit.ci95[0] <= config.sigma <= sigma_fit.ci95[1])

    def test_sigma_estimate_reports_uncertainty(self):
        returns = [0.2, -0.2, 0.2, -0.2, 0.2, -0.2]
        estimate = estimate_sigma(returns, 0.01)
        self.assertAlmostEqual(estimate.value, 2.1908902300206643)
        self.assertLess(estimate.ci95[0], estimate.value)
        self.assertGreater(estimate.ci95[1], estimate.value)

    def test_idealized_runs_reproduce_and_share_price_path(self):
        config = SimConfig()
        as_run = simulate_idealized(config, 123, "as")
        repeated = simulate_idealized(config, 123, "as")
        symmetric = simulate_idealized(config, 123, "symmetric")
        self.assertEqual(as_run, repeated)
        self.assertEqual(as_run.mid_prices, symmetric.mid_prices)
        self.assertEqual(len(as_run.mid_prices), config.steps + 1)

    def test_full_book_maker_fills_are_matching_engine_trades(self):
        result = simulate_full_book(SimConfig(), 0)
        self.assertEqual(result.strategy, "full_book")
        self.assertGreater(result.bid_fills + result.ask_fills, 0)
        self.assertEqual(result.final_inventory, result.bid_fills - result.ask_fills)

    def test_tiny_poisson_intensity_never_produces_negative_count(self):
        import random

        self.assertEqual(_poisson(random.Random(1), 1e-20), 0)

    def test_estimated_parameters_remain_finite_and_counts_nonnegative(self):
        result = simulate_idealized(SimConfig(), 7, estimated=(140.0, 1.5, 2.0))
        self.assertGreaterEqual(result.bid_fills, 0)
        self.assertGreaterEqual(result.ask_fills, 0)
        self.assertTrue(math.isfinite(result.pnl))

    def test_inventory_limit_and_fees(self):
        limited = SimConfig(inventory_limit=2)
        result = simulate_idealized(limited, 19)
        self.assertLessEqual(max(abs(value) for value in result.inventories), 2)

        free = simulate_idealized(SimConfig(), 19)
        charged = simulate_idealized(SimConfig(fee_per_unit=0.25), 19)
        self.assertEqual((free.bid_fills, free.ask_fills), (charged.bid_fills, charged.ask_fills))
        self.assertAlmostEqual(
            free.pnl - charged.pnl, (free.bid_fills + free.ask_fills) * 0.25
        )

    def test_full_book_latency_is_seed_reproducible(self):
        config = SimConfig(latency_steps=2)
        self.assertEqual(
            simulate_full_book(config, 7),
            simulate_full_book(config, 7),
        )

    def test_rolling_estimates_use_history_and_are_reproducible(self):
        config = SimConfig(rolling_estimation=True)
        first = simulate_idealized(config, 42)
        second = simulate_idealized(config, 42)
        self.assertEqual(first, second)
        self.assertEqual(set(first.estimated_parameters), {"A", "k", "sigma"})
        self.assertGreater(first.estimated_parameters["A"], 0)
        self.assertGreater(first.estimated_parameters["k"], 0)

    def test_informed_flow_does_not_change_market_maker_price_information(self):
        ordinary = simulate_idealized(SimConfig(), 73)
        informed = simulate_idealized(SimConfig(informed_fraction=0.75), 73)
        self.assertEqual(ordinary.mid_prices, informed.mid_prices)


if __name__ == "__main__":
    unittest.main()
