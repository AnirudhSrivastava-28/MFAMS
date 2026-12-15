"""Command-line entry point: python -m mfams --config configs/default.json ..."""

from __future__ import annotations

import argparse
import json

from .experiments import run_experiments, run_informed_modification_experiment
from .simulation import SimConfig, simulate_full_book, simulate_idealized


def main() -> None:
    parser = argparse.ArgumentParser(description="Reproducible A-S market-making experiments")
    parser.add_argument("--config", default="configs/default.json", help="JSON simulation configuration")
    commands = parser.add_subparsers(dest="command", required=True)
    idealized = commands.add_parser("idealized", help="run idealized Poisson-fill simulation")
    idealized.add_argument("--seed", type=int, default=1)
    idealized.add_argument("--strategy", choices=("as", "symmetric"), default="as")
    full_book = commands.add_parser("full-book", help="run matching-engine order-book simulation")
    full_book.add_argument("--seed", type=int, default=1)
    experiments = commands.add_parser("experiments", help="run paired-seed strategy and regime sweeps")
    experiments.add_argument("--seeds", type=int, default=20)
    experiments.add_argument("--output", default="results")
    args = parser.parse_args()
    config = SimConfig.from_json(args.config)
    config.validate()

    if args.command == "idealized":
        result = simulate_idealized(config, args.seed, args.strategy)
        print(json.dumps({
            "strategy": result.strategy,
            "seed": result.seed,
            "pnl": result.pnl,
            "final_inventory": result.final_inventory,
            "bid_fills": result.bid_fills,
            "ask_fills": result.ask_fills,
        }, indent=2))
    elif args.command == "full-book":
        result = simulate_full_book(config, args.seed)
        print(json.dumps({
            "strategy": result.strategy,
            "seed": result.seed,
            "pnl": result.pnl,
            "final_inventory": result.final_inventory,
            "bid_fills": result.bid_fills,
            "ask_fills": result.ask_fills,
        }, indent=2))
    else:
        rows = run_experiments(args.output, seeds=tuple(range(args.seeds)), base_config=config)
        print(f"Wrote {len(rows)} strategy summaries and calibration estimates to {args.output}")
        fresh = run_informed_modification_experiment(args.output)
        print(
            "Fresh-seed informed-flow PnL means: "
            f"{fresh['as']['pnl']:.2f} A-S, "
            f"{fresh['symmetric']['pnl']:.2f} symmetric, "
            f"{fresh['informed_guard']['pnl']:.2f} spread guard"
        )


if __name__ == "__main__":
    main()
