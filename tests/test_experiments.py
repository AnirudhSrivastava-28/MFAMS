import unittest
import csv
import random
from pathlib import Path
from tempfile import TemporaryDirectory

from lob_sim.experiments import (
    paired_difference_summary,
    run_experiment_suite,
    run_experiments,
    run_trend_comparison,
    summarize,
    write_results,
)
from lob_sim.simulation import SimulationConfig


class ExperimentTests(unittest.TestCase):
    def test_summary_reports_sample_std_and_mean_ci(self):
        mean, std, low, high = summarize([1.0, 3.0])
        self.assertEqual(mean, 2.0)
        self.assertAlmostEqual(std, 2**0.5)
        self.assertLess(low, mean)
        self.assertGreater(high, mean)

    def test_paired_difference_reports_reproducible_bootstrap_and_normal_intervals(self):
        first = paired_difference_summary(
            [1.0, 2.0, 3.0],
            regime="baseline",
            gamma=0.1,
            comparison="assumed_minus_symmetric",
            rng=random.Random(23),
            bootstrap_resamples=100,
        )
        second = paired_difference_summary(
            [1.0, 2.0, 3.0],
            regime="baseline",
            gamma=0.1,
            comparison="assumed_minus_symmetric",
            rng=random.Random(23),
            bootstrap_resamples=100,
        )
        self.assertEqual(first, second)
        self.assertEqual(first["mean_difference"], 2.0)
        self.assertEqual(first["sample_std_difference"], 1.0)
        self.assertLess(first["normal_ci95_low"], 2.0)
        self.assertGreater(first["normal_ci95_high"], 2.0)
        self.assertLessEqual(first["bootstrap_ci95_low"], 2.0)
        self.assertGreaterEqual(first["bootstrap_ci95_high"], 2.0)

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

    def test_suite_writes_paired_and_full_book_diagnostics(self):
        report = run_experiment_suite(
            SimulationConfig(horizon=0.05, dt=0.005),
            seeds=2,
            gammas=(0.1,),
            regimes=("baseline",),
        )
        self.assertEqual(len(report.paired_rows), 3)
        self.assertTrue(
            all(row["seeds"] == 2 for row in report.paired_rows)
        )
        with TemporaryDirectory() as directory:
            output = Path(directory)
            write_results(
                report,
                output,
                SimulationConfig(horizon=0.05, dt=0.005),
            )
            with (output / "fill_curve.csv").open(newline="") as handle:
                bins = list(csv.DictReader(handle))
            self.assertTrue(any(row["sample"] == "baseline" for row in bins))
            self.assertTrue(all("observations" in row for row in bins))
            self.assertTrue((output / "paired_summary.csv").is_file())
            self.assertTrue((output / "estimation_usage.csv").is_file())
            self.assertTrue((output / "quote_distance_summary.csv").is_file())
            self.assertIn("observations=", (output / "fill_curve.svg").read_text())


if __name__ == "__main__":
    unittest.main()
