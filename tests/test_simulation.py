import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from lob_sim.simulation import SimulationConfig, simulate_book


class FullBookSimulationTests(unittest.TestCase):
    def test_config_round_trip_is_reproducible(self):
        config = SimulationConfig(inventory_limit=4, maker_fee_per_lot=0.01)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "run.json"
            config.to_json(path)
            self.assertEqual(SimulationConfig.from_json(path), config)

    def test_seed_reproducibility_and_fill_accounting(self):
        config = SimulationConfig(horizon=0.1, dt=0.005)
        first = simulate_book(config, strategy="assumed", seed=41)
        second = simulate_book(config, strategy="assumed", seed=41)
        self.assertEqual(first, second)
        self.assertEqual(first.fills, first.buy_fills + first.sell_fills)
        self.assertGreater(first.fill_observations, 0)

    def test_estimated_strategy_reports_past_data_fit(self):
        config = SimulationConfig(horizon=0.3, dt=0.005)
        result = simulate_book(config, strategy="estimated", seed=7)
        self.assertGreater(result.fill_observations, 0)
        if result.estimated_A is not None:
            self.assertGreater(result.estimated_A.value, 0)
            self.assertGreaterEqual(result.estimated_k.value, 0)
        quote_steps = round(config.horizon / config.dt)
        self.assertEqual(
            result.estimated_sigma_used_steps + result.assumed_sigma_fallback_steps,
            quote_steps,
        )
        self.assertEqual(
            result.estimated_A_used_steps + result.assumed_A_fallback_steps,
            quote_steps,
        )
        self.assertEqual(
            result.estimated_k_used_steps + result.assumed_k_fallback_steps,
            quote_steps,
        )

    def test_invalid_strategy_rejected(self):
        with self.assertRaises(ValueError):
            simulate_book(SimulationConfig(), strategy="future_oracle", seed=1)
        with self.assertRaises(ValueError):
            simulate_book(SimulationConfig(assumed_k=0), strategy="assumed", seed=1)

    def test_inventory_limit_fees_and_latency(self):
        limited = simulate_book(
            SimulationConfig(horizon=0.5, inventory_limit=1),
            strategy="assumed",
            seed=19,
        )
        self.assertLessEqual(abs(limited.final_inventory), 1)

        free = simulate_book(
            SimulationConfig(horizon=0.2), strategy="assumed", seed=21
        )
        charged = simulate_book(
            SimulationConfig(horizon=0.2, maker_fee_per_lot=0.01),
            strategy="assumed",
            seed=21,
        )
        self.assertAlmostEqual(charged.fees_paid, charged.fills * 0.01)
        self.assertAlmostEqual(free.pnl - charged.pnl, charged.fees_paid)

        delayed = simulate_book(
            SimulationConfig(horizon=0.05, latency_steps=20),
            strategy="assumed",
            seed=3,
        )
        self.assertEqual(delayed.fills, 0)


if __name__ == "__main__":
    unittest.main()
