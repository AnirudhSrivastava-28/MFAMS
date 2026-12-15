"""Paired-seed experiments, descriptive intervals, and dependency-free SVG plots."""

from __future__ import annotations

import csv
import math
import statistics
from dataclasses import asdict, replace
from pathlib import Path
from xml.sax.saxutils import escape

from .estimation import FillObservation, estimate_sigma, fit_fill_curve
from .simulation import SimConfig, SimulationResult, simulate_idealized


SCENARIOS = {
    "base": {},
    "high_volatility": {"sigma": 4.0},
    "trend": {"drift": 1.0},
    "thin_liquidity": {"A": 70.0},
    "informed": {"informed_fraction": 0.75},
}


def _summary(values: list[float]) -> tuple[float, float, float, float]:
    average = statistics.mean(values)
    deviation = statistics.stdev(values) if len(values) > 1 else 0.0
    half_width = 1.96 * deviation / math.sqrt(len(values)) if values else 0.0
    return average, deviation, average - half_width, average + half_width


def run_experiments(
    output_dir: str | Path,
    *,
    seeds: tuple[int, ...] = tuple(range(20)),
    calibration_seeds: tuple[int, ...] = (91001, 91002, 91003, 91004),
    gammas: tuple[float, ...] = (0.05, 0.1, 0.2),
    base_config: SimConfig | None = None,
) -> list[dict[str, float | int | str]]:
    """Run fixed calibration then evaluate strategies on shared, independent seeds."""
    base_config = base_config or SimConfig()
    if len(seeds) < 2:
        raise ValueError("at least two evaluation seeds are needed for uncertainty")
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, float | int | str]] = []
    fit_rows: list[dict[str, float | int | str]] = []
    chart_fits: dict[str, tuple[list[FillObservation], float, float]] = {}

    for scenario, overrides in SCENARIOS.items():
        for gamma in gammas:
            config = replace(base_config, gamma=gamma, **overrides)
            calibration_observations: list[FillObservation] = []
            calibration_returns: list[float] = []
            for seed in calibration_seeds:
                calibration = simulate_idealized(config, seed, "as")
                calibration_observations.extend(calibration.observations)
                calibration_returns.extend(
                    next_price - price
                    for price, next_price in zip(calibration.mid_prices, calibration.mid_prices[1:])
                )
            fill_fit = fit_fill_curve(calibration_observations)
            sigma_fit = estimate_sigma(calibration_returns, config.horizon / config.steps)
            estimated = (fill_fit.A.value, fill_fit.k.value, sigma_fit.value)
            fit_rows.append({
                "scenario": scenario,
                "gamma": gamma,
                "sigma": sigma_fit.value,
                "sigma_se": sigma_fit.standard_error,
                "sigma_ci95_low": sigma_fit.ci95[0],
                "sigma_ci95_high": sigma_fit.ci95[1],
                "A": fill_fit.A.value,
                "A_se": fill_fit.A.standard_error,
                "A_ci95_low": fill_fit.A.ci95[0],
                "A_ci95_high": fill_fit.A.ci95[1],
                "k": fill_fit.k.value,
                "k_se": fill_fit.k.standard_error,
                "k_ci95_low": fill_fit.k.ci95[0],
                "k_ci95_high": fill_fit.k.ci95[1],
                "fill_curve_poisson_pseudo_r_squared": fill_fit.poisson_pseudo_r_squared,
                "fill_curve_observations": fill_fit.observations,
                "fill_curve_converged": int(fill_fit.converged),
            })
            if scenario == "base" and gamma == gammas[0]:
                chart_fits[scenario] = (calibration_observations, fill_fit.A.value, fill_fit.k.value)

            outcomes: dict[str, list[SimulationResult]] = {
                "A-S assumed": [],
                "symmetric": [],
                "A-S estimated": [],
            }
            for seed in seeds:
                outcomes["A-S assumed"].append(simulate_idealized(config, seed, "as"))
                outcomes["symmetric"].append(simulate_idealized(config, seed, "symmetric"))
                outcomes["A-S estimated"].append(simulate_idealized(
                    config, seed, "as", estimated=estimated
                ))
            for strategy, runs in outcomes.items():
                metrics = {
                    "pnl": [run.pnl for run in runs],
                    "final_inventory": [float(run.final_inventory) for run in runs],
                    "fills": [float(run.bid_fills + run.ask_fills) for run in runs],
                }
                row: dict[str, float | int | str] = {
                    "scenario": scenario,
                    "gamma": gamma,
                    "strategy": strategy,
                    "seeds": len(seeds),
                }
                for metric, values in metrics.items():
                    avg, sd, low, high = _summary(values)
                    row.update({
                        f"{metric}_mean": avg,
                        f"{metric}_std": sd,
                        f"{metric}_ci95_low": low,
                        f"{metric}_ci95_high": high,
                    })
                rows.append(row)

    _write_csv(output / "experiment_summary.csv", rows)
    _write_csv(output / "parameter_estimates.csv", fit_rows)
    if chart_fits:
        observations, A, k = chart_fits["base"]
        _write_fill_plot(output / "fill_curve.svg", observations, A, k)
    _write_pnl_plot(output / "pnl_by_gamma.svg", rows, tuple(SCENARIOS))
    return rows


def run_informed_modification_experiment(
    output_dir: str | Path,
    *,
    seeds: tuple[int, ...] = tuple(range(1000, 1100)),
) -> dict[str, dict[str, float]]:
    """Test symmetric quoting and a spread guard on fresh paired seeds."""
    config = replace(SimConfig(), gamma=0.1, informed_fraction=0.75)
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    runs = {
        strategy: [simulate_idealized(config, seed, strategy) for seed in seeds]
        for strategy in ("as", "symmetric", "informed_guard")
    }
    summary: dict[str, dict[str, float]] = {}
    rows = []
    for strategy, outcomes in runs.items():
        metrics = {
            "pnl": [run.pnl for run in outcomes],
            "final_inventory": [float(run.final_inventory) for run in outcomes],
            "fills": [float(run.bid_fills + run.ask_fills) for run in outcomes],
        }
        summary[strategy] = {}
        row: dict[str, float | int | str] = {"strategy": strategy, "seeds": len(seeds)}
        for metric, values in metrics.items():
            average, deviation, lower, upper = _summary(values)
            summary[strategy][metric] = average
            row.update({
                f"{metric}_mean": average,
                f"{metric}_std": deviation,
                f"{metric}_ci95_low": lower,
                f"{metric}_ci95_high": upper,
            })
        rows.append(row)
    _write_csv(Path(output_dir) / "informed_modification_fresh_seed.csv", rows)
    return summary


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        return
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _svg_start(title: str, width: int = 760, height: int = 480) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="white"/>',
        f'<text x="{width / 2}" y="28" text-anchor="middle" font-size="18">{escape(title)}</text>',
    ]


def _write_fill_plot(path: Path, observations: list[FillObservation], A: float, k: float) -> None:
    width, height = 760, 480
    points = 45
    max_distance = max(item.distance for item in observations) or 1.0
    max_rate = max(item.fills / item.exposure for item in observations if item.exposure) or 1.0
    max_rate = max(max_rate, A)
    lines = _svg_start("Calibration data and fitted exponential fill rate")
    lines.extend([
        '<line x1="70" y1="410" x2="720" y2="410" stroke="black"/>',
        '<line x1="70" y1="55" x2="70" y2="410" stroke="black"/>',
        '<text x="395" y="458" text-anchor="middle">Quote distance from mid (price units)</text>',
        '<text x="18" y="230" transform="rotate(-90 18 230)" text-anchor="middle">Fill rate (fills / time)</text>',
    ])
    for item in observations:
        if item.fills:
            x = 70 + 650 * item.distance / max_distance
            rate = item.fills / item.exposure
            y = 410 - 355 * rate / max_rate
            lines.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2" fill="#2878b5" opacity=".22"/>')
    curve = []
    for index in range(points + 1):
        distance = max_distance * index / points
        x = 70 + 650 * distance / max_distance
        y = 410 - 355 * A * math.exp(-k * distance) / max_rate
        curve.append(f"{x:.2f},{y:.2f}")
    lines.append(f'<polyline points="{" ".join(curve)}" fill="none" stroke="#d62728" stroke-width="2"/>')
    lines.extend([
        f'<text x="490" y="65" font-size="12">fit: A={A:.2f}, k={k:.3f}</text>',
        '<circle cx="500" cy="85" r="3" fill="#2878b5"/><text x="510" y="89" font-size="12">observed steps</text>',
        '<line x1="500" y1="105" x2="520" y2="105" stroke="#d62728" stroke-width="2"/><text x="525" y="109" font-size="12">Poisson fit</text>',
        "</svg>",
    ])
    path.write_text("\n".join(lines))


def _write_pnl_plot(
    path: Path,
    rows: list[dict[str, float | int | str]],
    scenarios: tuple[str, ...],
) -> None:
    strategies = ("A-S assumed", "symmetric", "A-S estimated")
    colors = ("#1f77b4", "#ff7f0e", "#2ca02c")
    lines = _svg_start("Mean PnL by risk aversion (independent paired seeds)")
    for panel, scenario in enumerate(scenarios):
        x0 = 85 + (panel % 2) * 350
        y0 = 75 + (panel // 2) * 190
        matches = [row for row in rows if row["scenario"] == scenario]
        if not matches:
            continue
        gammas = sorted({float(row["gamma"]) for row in matches})
        pnl_values = [float(row["pnl_mean"]) for row in matches]
        low, high = min(pnl_values), max(pnl_values)
        if low == high:
            low, high = low - 1, high + 1
        lines.extend([
            f'<text x="{x0 + 130}" y="{y0}" text-anchor="middle" font-size="13">{escape(str(scenario))}</text>',
            f'<line x1="{x0}" y1="{y0 + 120}" x2="{x0 + 260}" y2="{y0 + 120}" stroke="black"/>',
            f'<line x1="{x0}" y1="{y0 + 15}" x2="{x0}" y2="{y0 + 120}" stroke="black"/>',
        ])
        for strategy, color in zip(strategies, colors):
            selected = sorted(
                (row for row in matches if row["strategy"] == strategy),
                key=lambda row: float(row["gamma"]),
            )
            coords = []
            for row in selected:
                gamma = float(row["gamma"])
                x = x0 + 30 + 220 * (gammas.index(gamma) / max(1, len(gammas) - 1))
                y = y0 + 120 - 105 * (float(row["pnl_mean"]) - low) / (high - low)
                coords.append(f"{x:.1f},{y:.1f}")
            lines.append(f'<polyline points="{" ".join(coords)}" fill="none" stroke="{color}" stroke-width="2"/>')
        lines.extend([
            f'<text x="{x0 + 130}" y="{y0 + 145}" text-anchor="middle" font-size="10">gamma</text>',
            f'<text x="{x0 - 4}" y="{y0 + 14}" text-anchor="end" font-size="9">{high:.1f}</text>',
            f'<text x="{x0 - 4}" y="{y0 + 121}" text-anchor="end" font-size="9">{low:.1f}</text>',
        ])
    for index, (strategy, color) in enumerate(zip(strategies, colors)):
        x = 80 + index * 205
        lines.append(f'<line x1="{x}" y1="455" x2="{x + 20}" y2="455" stroke="{color}" stroke-width="2"/>')
        lines.append(f'<text x="{x + 25}" y="459" font-size="11">{escape(strategy)}</text>')
    lines.append("</svg>")
    path.write_text("\n".join(lines))
