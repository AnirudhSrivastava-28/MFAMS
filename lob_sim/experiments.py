"""Paired-seed parameter and market-regime experiments."""

from __future__ import annotations

import argparse
import csv
import math
import random
import statistics
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .estimation import FillCurveEstimate, UnidentifiableFitError, estimate_fill_curve
from .model import poisson_count
from .simulation import Regime, SimulationConfig, simulate_book


REGIMES = {
    "baseline": Regime(),
    "high_volatility": Regime(name="high_volatility", sigma=5.0),
    "trending": Regime(name="trending", sigma=2.0, drift=2.5),
    "thin_liquidity": Regime(
        name="thin_liquidity", sigma=2.0, limit_rate=15.0, market_rate=70.0
    ),
    "informed": Regime(name="informed", sigma=2.0, informed_strength=0.8),
}
STRATEGIES = ("assumed", "estimated", "symmetric")
METRICS = ("pnl", "final_inventory", "fills")
BOOTSTRAP_SEED = 271828
BOOTSTRAP_RESAMPLES = 10_000
FILL_DISTANCE_BIN_WIDTH = 0.05


@dataclass(frozen=True)
class ExperimentReport:
    summary_rows: list[dict[str, object]]
    paired_rows: list[dict[str, object]]
    estimation_rows: list[dict[str, object]]
    fill_observations_by_regime: dict[str, list[tuple[float, float, int]]]
    diagnostic_gamma: float


def summarize(values: list[float]) -> tuple[float, float, float, float]:
    mean = sum(values) / len(values)
    if len(values) < 2:
        return mean, 0.0, mean, mean
    std = math.sqrt(sum((value - mean) ** 2 for value in values) / (len(values) - 1))
    margin = 1.96 * std / math.sqrt(len(values))
    return mean, std, mean - margin, mean + margin


def run_experiments(
    base: SimulationConfig,
    *,
    seeds: int = 20,
    gammas: tuple[float, ...] = (0.05, 0.1, 0.2),
    regimes: tuple[str, ...] = tuple(REGIMES),
) -> list[dict[str, object]]:
    return run_experiment_suite(
        base, seeds=seeds, gammas=gammas, regimes=regimes
    ).summary_rows


def run_experiment_suite(
    base: SimulationConfig,
    *,
    seeds: int = 20,
    gammas: tuple[float, ...] = (0.05, 0.1, 0.2),
    regimes: tuple[str, ...] = tuple(REGIMES),
) -> ExperimentReport:
    if seeds < 2:
        raise ValueError("at least two seeds are required for sample standard deviation")
    if not gammas:
        raise ValueError("at least one gamma value is required")
    if not regimes:
        raise ValueError("at least one regime is required")
    unknown = set(regimes) - set(REGIMES)
    if unknown:
        raise ValueError(f"unknown regimes: {', '.join(sorted(unknown))}")
    summary_rows: list[dict[str, object]] = []
    paired_rows: list[dict[str, object]] = []
    estimation_rows: list[dict[str, object]] = []
    diagnostic_gamma = next(
        (gamma for gamma in gammas if math.isclose(gamma, 0.1)),
        gammas[0],
    )
    fill_observations_by_regime = {name: [] for name in regimes}
    bootstrap_rng = random.Random(BOOTSTRAP_SEED)
    for regime_name in regimes:
        for gamma in gammas:
            config = replace(base, gamma=gamma, regime=REGIMES[regime_name])
            outcomes = {strategy: [] for strategy in STRATEGIES}
            for seed in range(seeds):
                for strategy in STRATEGIES:
                    outcomes[strategy].append(
                        simulate_book(config, strategy=strategy, seed=seed)
                    )
            for strategy, results in outcomes.items():
                row: dict[str, object] = {
                    "regime": regime_name,
                    "gamma": gamma,
                    "strategy": strategy,
                    "seeds": seeds,
                    "fill_fit_failures": sum(
                        result.fill_fit_failure is not None for result in results
                    ),
                    "mean_estimated_sigma": _mean_optional(
                        [result.estimated_sigma.value if result.estimated_sigma else None for result in results]
                    ),
                    "mean_estimated_sigma_se": _mean_optional(
                        [result.estimated_sigma.standard_error if result.estimated_sigma else None for result in results]
                    ),
                    "mean_estimated_sigma_ci95_low": _mean_optional(
                        [result.estimated_sigma.lower_95 if result.estimated_sigma else None for result in results]
                    ),
                    "mean_estimated_sigma_ci95_high": _mean_optional(
                        [result.estimated_sigma.upper_95 if result.estimated_sigma else None for result in results]
                    ),
                    "mean_estimated_A": _mean_optional(
                        [result.estimated_A.value if result.estimated_A else None for result in results]
                    ),
                    "mean_estimated_A_se": _mean_optional(
                        [result.estimated_A.standard_error if result.estimated_A else None for result in results]
                    ),
                    "mean_estimated_A_ci95_low": _mean_optional(
                        [result.estimated_A.lower_95 if result.estimated_A else None for result in results]
                    ),
                    "mean_estimated_A_ci95_high": _mean_optional(
                        [result.estimated_A.upper_95 if result.estimated_A else None for result in results]
                    ),
                    "mean_estimated_k": _mean_optional(
                        [result.estimated_k.value if result.estimated_k else None for result in results]
                    ),
                    "mean_estimated_k_se": _mean_optional(
                        [result.estimated_k.standard_error if result.estimated_k else None for result in results]
                    ),
                    "mean_estimated_k_ci95_low": _mean_optional(
                        [result.estimated_k.lower_95 if result.estimated_k else None for result in results]
                    ),
                    "mean_estimated_k_ci95_high": _mean_optional(
                        [result.estimated_k.upper_95 if result.estimated_k else None for result in results]
                    ),
                }
                for metric in METRICS:
                    values = [float(getattr(result, metric)) for result in results]
                    mean, std, low, high = summarize(values)
                    row.update(
                        {
                            f"{metric}_mean": mean,
                            f"{metric}_std": std,
                            f"{metric}_ci95_low": low,
                            f"{metric}_ci95_high": high,
                        }
                    )
                summary_rows.append(row)

            for comparison, left, right in (
                ("assumed_minus_symmetric", "assumed", "symmetric"),
                ("estimated_minus_assumed", "estimated", "assumed"),
                ("estimated_minus_symmetric", "estimated", "symmetric"),
            ):
                differences = [
                    float(left_result.pnl - right_result.pnl)
                    for left_result, right_result in zip(
                        outcomes[left], outcomes[right]
                    )
                ]
                paired_rows.append(
                    paired_difference_summary(
                        differences,
                        regime=regime_name,
                        gamma=gamma,
                        comparison=comparison,
                        rng=bootstrap_rng,
                    )
                )

            estimated_results = outcomes["estimated"]
            sigma_values = [
                result.estimated_sigma.value
                for result in estimated_results
                if result.estimated_sigma is not None
            ]
            sigma_mean, sigma_std, _, _ = summarize(sigma_values) if sigma_values else (
                "unidentified",
                "unidentified",
                "unidentified",
                "unidentified",
            )
            estimation_row: dict[str, object] = {
                "regime": regime_name,
                "gamma": gamma,
                "seeds": seeds,
                "true_sigma": config.regime.sigma,
                "estimated_sigma_mean": sigma_mean,
                "estimated_sigma_std": sigma_std,
                "estimated_sigma_observations": len(sigma_values),
            }
            for field in (
                "estimated_sigma_used_steps",
                "assumed_sigma_fallback_steps",
                "estimated_A_used_steps",
                "assumed_A_fallback_steps",
                "estimated_k_used_steps",
                "assumed_k_fallback_steps",
            ):
                mean, std, _, _ = summarize(
                    [float(getattr(result, field)) for result in estimated_results]
                )
                estimation_row[f"{field}_mean"] = mean
                estimation_row[f"{field}_std"] = std
            estimation_rows.append(estimation_row)

            if math.isclose(gamma, diagnostic_gamma):
                fill_observations_by_regime[regime_name].extend(
                    observation
                    for result in estimated_results
                    for observation in result.fill_observations_data
                )

    return ExperimentReport(
        summary_rows=summary_rows,
        paired_rows=paired_rows,
        estimation_rows=estimation_rows,
        fill_observations_by_regime=fill_observations_by_regime,
        diagnostic_gamma=diagnostic_gamma,
    )


def paired_difference_summary(
    differences: list[float],
    *,
    regime: str,
    gamma: float,
    comparison: str,
    rng: random.Random,
    bootstrap_resamples: int = BOOTSTRAP_RESAMPLES,
) -> dict[str, object]:
    mean, std, normal_low, normal_high = summarize(differences)
    sample_size = len(differences)
    bootstrap_means = [
        sum(differences[rng.randrange(sample_size)] for _ in range(sample_size))
        / sample_size
        for _ in range(bootstrap_resamples)
    ]
    bootstrap_means.sort()
    return {
        "regime": regime,
        "gamma": gamma,
        "comparison": comparison,
        "seeds": sample_size,
        "mean_difference": mean,
        "sample_std_difference": std,
        "normal_ci95_low": normal_low,
        "normal_ci95_high": normal_high,
        "bootstrap_ci95_low": _percentile(bootstrap_means, 0.025),
        "bootstrap_ci95_high": _percentile(bootstrap_means, 0.975),
        "bootstrap_resamples": bootstrap_resamples,
        "bootstrap_seed": BOOTSTRAP_SEED,
    }


def _percentile(sorted_values: list[float], percentile: float) -> float:
    position = percentile * (len(sorted_values) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    fraction = position - lower
    return sorted_values[lower] * (1.0 - fraction) + sorted_values[upper] * fraction


def run_trend_comparison(
    base: SimulationConfig,
    *,
    seeds: int = 200,
    first_seed: int = 10000,
) -> list[dict[str, object]]:
    """Evaluate the drift-aware change on a seed range separate from core runs."""
    if seeds < 2:
        raise ValueError("at least two fresh seeds are required")
    config = replace(base, regime=REGIMES["trending"])
    baseline = []
    trend_aware = []
    for seed in range(first_seed, first_seed + seeds):
        baseline.append(simulate_book(config, strategy="assumed", seed=seed))
        trend_aware.append(simulate_book(config, strategy="trend_aware", seed=seed))
    paired_pnl_deltas = [
        changed.pnl - original.pnl
        for original, changed in zip(baseline, trend_aware)
    ]
    delta_mean, delta_std, delta_low, delta_high = summarize(paired_pnl_deltas)
    rows = []
    for strategy, results in (("assumed", baseline), ("trend_aware", trend_aware)):
        row: dict[str, object] = {
            "regime": "trending",
            "strategy": strategy,
            "seeds": seeds,
            "first_seed": first_seed,
        }
        for metric in METRICS:
            mean, std, low, high = summarize(
                [float(getattr(result, metric)) for result in results]
            )
            row.update(
                {
                    f"{metric}_mean": mean,
                    f"{metric}_std": std,
                    f"{metric}_ci95_low": low,
                    f"{metric}_ci95_high": high,
                }
            )
        row.update(
            {
                "paired_pnl_delta_mean": delta_mean,
                "paired_pnl_delta_std": delta_std,
                "paired_pnl_delta_ci95_low": delta_low,
                "paired_pnl_delta_ci95_high": delta_high,
            }
        )
        rows.append(row)
    return rows


def _mean_optional(values: list[float | None]) -> float | str:
    present = [value for value in values if value is not None and math.isfinite(value)]
    return sum(present) / len(present) if present else "unidentified"


def write_results(
    report: ExperimentReport,
    output_dir: str | Path,
    config: SimulationConfig,
) -> None:
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    _write_dict_rows(target / "summary.csv", report.summary_rows)
    _write_dict_rows(target / "paired_summary.csv", report.paired_rows)
    _write_dict_rows(target / "estimation_usage.csv", report.estimation_rows)
    write_metric_plot(report.summary_rows, target / "pnl_by_gamma.svg", "pnl")
    write_metric_plot(
        report.summary_rows, target / "inventory_by_gamma.svg", "final_inventory"
    )
    write_fill_curve_diagnostic(config, target, report)
    trend_rows = run_trend_comparison(config)
    _write_dict_rows(target / "trend_modification.csv", trend_rows)


def _write_dict_rows(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        raise ValueError(f"cannot write empty results to {path}")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=list(rows[0]), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


def write_fill_curve_diagnostic(
    config: SimulationConfig,
    output_dir: Path,
    report: ExperimentReport,
) -> None:
    ideal_rng = random.Random(2026)
    ideal_data = [
        (
            distance,
            1000.0,
            poisson_count(
                ideal_rng,
                1000.0
                * config.assumed_A
                * math.exp(-config.assumed_k * distance),
            ),
        )
        for distance in (i * 0.25 for i in range(13))
    ]
    ideal_fit = estimate_fill_curve(ideal_data)
    def grouped(
        data: list[tuple[float, float, int]],
    ) -> list[tuple[float, float, float, int, int]]:
        bins: dict[int, list[float]] = {}
        for distance, exposure, count in data:
            key = round(distance / FILL_DISTANCE_BIN_WIDTH)
            total = bins.setdefault(key, [0.0, 0.0, 0.0])
            total[0] += exposure
            total[1] += count
            total[2] += 1
        return [
            (
                key * FILL_DISTANCE_BIN_WIDTH,
                fills / exposure,
                exposure,
                int(fills),
                int(observations),
            )
            for key, (exposure, fills, observations) in sorted(bins.items())
        ]

    ideal_points = grouped(ideal_data)
    samples: list[
        tuple[
            str,
            list[tuple[float, float, float, int]],
            list[tuple[float, float, float, int, int]],
            FillCurveEstimate | None,
            str,
        ]
    ] = []
    ideal_status = "fit"
    samples.append(("idealized", ideal_data, ideal_points, ideal_fit, ideal_status))

    distance_rows = []
    for regime, data in report.fill_observations_by_regime.items():
        distances = [round(distance, 10) for distance, _, _ in data]
        if not distances:
            raise ValueError(f"no quote-distance observations for regime {regime}")
        fit = None
        try:
            fit = estimate_fill_curve(data)
            fit_status = "fit"
        except UnidentifiableFitError as error:
            fit_status = str(error)
        points = grouped(data)
        samples.append((regime, data, points, fit, fit_status))
        distance_rows.append(
            {
                "regime": regime,
                "gamma": report.diagnostic_gamma,
                "seeds": next(
                    int(row["seeds"])
                    for row in report.estimation_rows
                    if row["regime"] == regime
                    and math.isclose(float(row["gamma"]), report.diagnostic_gamma)
                ),
                "quote_observations": len(distances),
                "distance_min": min(distances),
                "distance_median": statistics.median(distances),
                "distance_max": max(distances),
                "distinct_distances": len(set(distances)),
                "fit_status": fit_status,
            }
        )
    _write_dict_rows(output_dir / "quote_distance_summary.csv", distance_rows)

    with (output_dir / "fill_curve.csv").open(
        "w", newline="", encoding="utf-8"
    ) as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(
            (
                "sample",
                "distance_bin_center",
                "observations",
                "fills",
                "exposure",
                "fills_per_unit_exposure",
                "fitted_rate",
                "fit_A",
                "fit_A_se",
                "fit_A_ci95_low",
                "fit_A_ci95_high",
                "fit_k",
                "fit_k_se",
                "fit_k_ci95_low",
                "fit_k_ci95_high",
                "fit_status",
            )
        )
        for sample, data, points, fit, status in samples:
            for distance, rate, exposure, fills, observations in points:
                writer.writerow(
                    (
                        sample,
                        distance,
                        observations,
                        fills,
                        exposure,
                        rate,
                        fit.rate(distance) if fit else "",
                        fit.A.value if fit else "",
                        fit.A.standard_error if fit else "",
                        fit.A.lower_95 if fit else "",
                        fit.A.upper_95 if fit else "",
                        fit.k.value if fit else "",
                        fit.k.standard_error if fit else "",
                        fit.k.lower_95 if fit else "",
                        fit.k.upper_95 if fit else "",
                        status,
                    )
                )

    width, panel_height = 920, 260
    height = 45 + panel_height * len(samples)
    left, right = 75, 850
    pieces = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<style>text{font:12px sans-serif}.title{font-size:15px;font-weight:bold}.axis{stroke:#555}.grid{stroke:#ddd}</style>',
        '<text x="20" y="24" class="title">Binned fills per exposure versus quote distance</text>',
    ]

    def add_panel(
        title: str,
        points: list[tuple[float, float, float, int, int]],
        fit: FillCurveEstimate | None,
        status: str,
        top: int,
    ) -> None:
        bottom = top + 215
        max_x = max((x for x, *_ in points), default=1.0)
        max_rate = max((rate for _, rate, *_ in points), default=1.0)
        if fit is not None:
            max_rate = max(max_rate, fit.A.value)
        max_rate = max(max_rate, 1e-9)

        def coords(x: float, y: float) -> tuple[float, float]:
            return (
                left + x / max(max_x, 1e-9) * (right - left),
                bottom - y / max_rate * 180,
            )

        pieces.append(f'<text x="20" y="{top + 15}" class="title">{title}; {status}</text>')
        pieces.append(f'<line x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}" class="axis"/>')
        pieces.append(f'<line x1="{left}" y1="{top + 35}" x2="{left}" y2="{bottom}" class="axis"/>')
        for index in range(5):
            rate = max_rate * index / 4
            y = bottom - 180 * index / 4
            pieces.append(f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" class="grid"/>')
            pieces.append(f'<text x="28" y="{y + 4:.1f}">{rate:.1f}</text>')
        for distance, rate, exposure, fills, observations in points:
            x, y = coords(distance, rate)
            pieces.append(
                f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3" fill="#2457a6">'
                f'<title>distance={distance:g}; observations={observations}; '
                f'fills={fills}; exposure={exposure:g}; rate={rate:g}</title></circle>'
            )
        if fit:
            line = [
                coords(max_x * i / 80, fit.rate(max_x * i / 80))
                for i in range(81)
            ]
            joined = " ".join(f"{x:.2f},{y:.2f}" for x, y in line)
            pieces.append(f'<polyline points="{joined}" fill="none" stroke="#cc4b37" stroke-width="2"/>')
        pieces.append(
            f'<text x="240" y="{bottom + 22}">Distance from midpoint (price units); hover points for bin counts</text>'
        )

    for index, (sample, data, points, fit, status) in enumerate(samples):
        if sample == "idealized":
            title = f"Idealized (true A={config.assumed_A:g}, k={config.assumed_k:g})"
        else:
            title = f"{sample} full book (gamma={report.diagnostic_gamma:g}, {len(data)} quote observations)"
        add_panel(title, points, fit, status, 35 + index * panel_height)
    pieces.append("</svg>")
    (output_dir / "fill_curve.svg").write_text(
        "\n".join(pieces) + "\n", encoding="utf-8"
    )


def write_metric_plot(
    rows: list[dict[str, object]], path: str | Path, metric: str
) -> None:
    regime_names = list(dict.fromkeys(str(row["regime"]) for row in rows))
    width, panel_height = 820, 190
    height = 50 + panel_height * len(regime_names)
    colors = {"assumed": "#2457a6", "estimated": "#cc4b37", "symmetric": "#32834a"}
    pieces = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<style>text{font:12px sans-serif}.title{font-size:16px;font-weight:bold}.axis{stroke:#555;stroke-width:1}.grid{stroke:#ddd;stroke-width:1}</style>',
        f'<text x="20" y="24" class="title">Mean {metric.replace("_", " ")} by gamma (bars: 95% CI)</text>',
    ]
    for panel, regime in enumerate(regime_names):
        y_top = 42 + panel * panel_height
        group = [row for row in rows if row["regime"] == regime]
        gammas = sorted({float(row["gamma"]) for row in group})
        low_values = [float(row[f"{metric}_ci95_low"]) for row in group]
        high_values = [float(row[f"{metric}_ci95_high"]) for row in group]
        y_min, y_max = min(low_values), max(high_values)
        if y_min == y_max:
            y_min, y_max = y_min - 1.0, y_max + 1.0
        x_left, x_right = 120, 690
        plot_top, plot_bottom = y_top + 20, y_top + 145
        pieces.append(f'<text x="20" y="{plot_top + 8}" class="title">{regime}</text>')
        pieces.append(
            f'<line x1="{x_left}" y1="{plot_bottom}" x2="{x_right}" y2="{plot_bottom}" class="axis"/>'
        )
        pieces.append(
            f'<line x1="{x_left}" y1="{plot_top}" x2="{x_left}" y2="{plot_bottom}" class="axis"/>'
        )
        for tick in range(5):
            y_value = y_min + (y_max - y_min) * tick / 4
            y = plot_bottom - (y_value - y_min) / (y_max - y_min) * (plot_bottom - plot_top)
            pieces.append(f'<line x1="{x_left}" y1="{y:.1f}" x2="{x_right}" y2="{y:.1f}" class="grid"/>')
            pieces.append(f'<text x="75" y="{y + 4:.1f}">{y_value:.2f}</text>')
        x_positions = {
            gamma: x_left + (x_right - x_left) * index / max(1, len(gammas) - 1)
            for index, gamma in enumerate(gammas)
        }
        for gamma, x in x_positions.items():
            pieces.append(f'<text x="{x - 12:.1f}" y="{plot_bottom + 17}">{gamma:g}</text>')
        for strategy in STRATEGIES:
            selected = sorted(
                (r for r in group if r["strategy"] == strategy),
                key=lambda r: float(r["gamma"]),
            )
            points = []
            for row in selected:
                gamma = float(row["gamma"])
                x = x_positions[gamma]
                mean = float(row[f"{metric}_mean"])
                low = float(row[f"{metric}_ci95_low"])
                high = float(row[f"{metric}_ci95_high"])
                y = plot_bottom - (mean - y_min) / (y_max - y_min) * (plot_bottom - plot_top)
                y_low = plot_bottom - (low - y_min) / (y_max - y_min) * (plot_bottom - plot_top)
                y_high = plot_bottom - (high - y_min) / (y_max - y_min) * (plot_bottom - plot_top)
                points.append(f"{x:.1f},{y:.1f}")
                pieces.append(f'<line x1="{x:.1f}" y1="{y_high:.1f}" x2="{x:.1f}" y2="{y_low:.1f}" stroke="{colors[strategy]}"/>')
                pieces.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{colors[strategy]}"/>')
            if points:
                pieces.append(
                    f'<polyline points="{" ".join(points)}" fill="none" stroke="{colors[strategy]}" stroke-width="2"/>'
                )
        for i, strategy in enumerate(STRATEGIES):
            x = 710 + (i % 2) * 80
            y = plot_top + (i // 2) * 16
            pieces.append(f'<text x="{x}" y="{y}" fill="{colors[strategy]}">{strategy}</text>')
    pieces.append("</svg>")
    Path(path).write_text("\n".join(pieces) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/baseline.json")
    parser.add_argument("--seeds", type=int, default=100)
    parser.add_argument("--output", default="results")
    parser.add_argument("--regimes", nargs="+", default=list(REGIMES))
    parser.add_argument("--gammas", nargs="+", type=float, default=[0.05, 0.1, 0.2])
    args = parser.parse_args()
    base = SimulationConfig.from_json(args.config)
    report = run_experiment_suite(
        base,
        seeds=args.seeds,
        gammas=tuple(args.gammas),
        regimes=tuple(args.regimes),
    )
    write_results(report, args.output, base)
    print(
        f"Wrote {len(report.summary_rows)} summary rows and "
        f"{len(report.paired_rows)} paired rows to {args.output}"
    )


if __name__ == "__main__":
    main()
