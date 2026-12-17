import unittest

from lob_sim.experiments import run_experiments, run_trend_comparison, summarize
from lob_sim.simulation import SimulationConfig


class ExperimentTests(unittest.TestCase):
    def test_summary_reports_sample_std_and_mean_ci(self):
        mean, std, low, high = summarize([1.0, 3.0])
        self.assertEqual(mean, 2.0)
        self.assertAlmostEqual(std, 2**0.5)
        self.assertLess(low, mean)
        self.assertGreater(high, mean)

    def test_paired_seed_experiment_has_all_required_metrics(self):
        rows = run_experiments(
            SimulationConfig(horizon=0.05, dt=0.005),
            seeds=2,
            gammas=(0.1,),
            regimes=("baseline",),
        )
        self.assertEqual({row["strategy"] for row in rows}, {"assumed", "estimated", "symmetric"})
        for row in rows:
            for metric in ("pnl", "final_inventory", "fills"):
                self.assertIn(f"{metric}_mean", row)
                self.assertIn(f"{metric}_std", row)
                self.assertIn(f"{metric}_ci95_low", row)
                self.assertIn(f"{metric}_ci95_high", row)

    def test_trend_change_uses_fresh_seed_pairing_and_reports_delta(self):
        rows = run_trend_comparison(
            SimulationConfig(horizon=0.05, dt=0.005), seeds=2, first_seed=500
        )
        self.assertEqual({row["strategy"] for row in rows}, {"assumed", "trend_aware"})
        self.assertTrue(all(row["first_seed"] == 500 for row in rows))
        self.assertIn("paired_pnl_delta_ci95_low", rows[0])


if __name__ == "__main__":
    unittest.main()
