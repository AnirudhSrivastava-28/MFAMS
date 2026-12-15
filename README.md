# MFAMS: Avellaneda–Stoikov market-making simulator

This standard-library-only Python project asks: **how well does the
Avellaneda–Stoikov (A–S) market-making model hold up when its inputs are
estimated and when market conditions change?** It is an educational research
simulator, not a trading system. The implementation and its choices are explained
in [`EXPLAIN.md`](EXPLAIN.md); unresolved scope choices are in
[`DECISIONS.md`](DECISIONS.md).

## Run it

Python 3.10+; no package installation or third-party dependency is needed.

```sh
python -m unittest discover -s tests -v
python -m mfams --config configs/default.json idealized --seed 7 --strategy as
python -m mfams --config configs/default.json full-book --seed 7
python -m mfams --config configs/default.json experiments --seeds 20 --output results
```

The JSON config is the run specification; every simulation also takes an explicit
seed. Defaults are `s0=100`, `T=1`, `sigma=2`, `dt=0.005`, `gamma=0.1`, `k=1.5`,
and `A=140`. Commands print run metrics or write CSV and SVG results. Experiment
evaluation seeds are shared across strategies, while parameter-calibration seeds
are separate and complete before evaluation starts. The full-book simulator
accepts `inventory_limit`, `fee_per_unit`, and `latency_steps`; the idealized
simulator also accepts `rolling_estimation`.

## Method and formulas

The mid-price `s` is a Brownian path with volatility `sigma` and optional drift.
At time `t`, A–S sets its reservation price `r` to

`r = s - q * gamma * sigma^2 * (T - t)`.

Here `q` is signed inventory (positive means long), `gamma > 0` is risk
aversion, `sigma` is price volatility per square-root time, `T` is the run
horizon, and `t` is current elapsed time. This shifts the dealer's fair quote
down when long and up when short. In code,
[`reservation_price`](mfams/simulation.py) calculates this term.

The model's total spread is

`spread = gamma * sigma^2 * (T - t) + (2 / gamma) * ln(1 + gamma / k)`.

`k > 0` controls how quickly fill intensity decays with quote distance. The
quotes are `r - spread/2` and `r + spread/2`; the symmetric comparison instead
centers quotes on `s` and uses the time-average A–S spread. The function
[`total_spread`](mfams/simulation.py) implements the equation.

For distance `d` from the mid, fill intensity is

`lambda(d) = A * exp(-k * d)`,

where `A > 0` is baseline fills per unit time. The idealized run samples
independent Poisson arrivals at each side's quote. The full-book run does **not**
use this formula for our fills: background orders and the market maker's orders
meet in the price-time-priority matching engine in [`mfams/book.py`](mfams/book.py).

## Results

`results/experiment_summary.csv` reports mean, sample standard deviation, and
normal-approximation 95% confidence intervals for PnL, final inventory, and
fill count. `results/parameter_estimates.csv` reports calibration estimates,
standard errors, approximate 95% intervals, and a Poisson deviance
pseudo-R-squared. Plots are
[`results/pnl_by_gamma.svg`](results/pnl_by_gamma.svg) and
[`results/fill_curve.svg`](results/fill_curve.svg); regenerate them with the
experiment command above.

The optional informed-flow modification comparison uses 100 fresh paired seeds
(1000–1099) and writes
[`results/informed_modification_fresh_seed.csv`](results/informed_modification_fresh_seed.csv).
At `gamma=0.1`, A–S mean PnL is 108.29 (95% interval 106.57–110.02), while
switching to symmetric mid-centered quotes with the average A–S spread gives
138.01 (132.93–143.08). The symmetric policy also has much larger PnL
standard deviation (25.88 vs 8.79); this is a stress-test result, not a
general recommendation. An analytic spread-widening guard was also tested and
performed worse (mean 82.70), so it is retained as a reported failed attempt,
not presented as an improvement.

These are simulated outcomes, not empirical market results. **Read the reported
numbers together with the seed count and the limitations below**; the symmetric
baseline can outperform A–S, and fitted values can be noisy or misspecified.
Do not treat small changes in sample means as evidence of superiority when
intervals overlap.

## Assumptions and limitations

- One instrument, one unit per idealized arrival, no market impact, and terminal
  PnL marked to the final simulated mid.
- Idealized fill arrivals are independent conditional on current quote distance;
  fills are not calibrated from historical exchange data.
- The full-book background flow is a deliberately simple stylized process, not a
  calibrated market. Its limit orders, market orders, and cancellations have
  fixed rates documented in the implementation.
- Estimation uses Brownian-return volatility and a Poisson likelihood for the
  exponential fill curve. Uncertainty is local/asymptotic; the reported fit
  diagnostic can be poor when the curve is misspecified or the distance range
  is narrow.
- The informed-trader scenario is a stylized stress test: an imperfect private
  signal, correlated with but not equal to the next price shock, conditions
  which side receives flow. Quotes see only the current mid. It is not a
  market-microstructure estimate.
- Fees and inventory limits are configurable. Full-book quote latency and
  idealized rolling estimation are implemented as optional stretch features.
- A symmetric-quote modification is tested on fresh seeds in the informed-flow
  stress test. Public-data calibration remains incomplete; no outside dataset is
  bundled or claimed.

## What remains weak

1. The full-book flow is artificial and not calibrated to a real venue.
2. The estimator's uncertainty relies on a local Poisson approximation; it does
   not capture model-selection uncertainty or regime drift.
3. Confidence intervals use a normal approximation and 20 default seeds; more
   independent seeds and robust statistical analysis are needed.
