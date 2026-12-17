# Avellaneda-Stoikov limit-order-book study

## Research question

How well does the Avellaneda-Stoikov (A-S, 2008) market-making model hold up
when its volatility and fill assumptions are estimated from past observations,
and when price and liquidity conditions change?

This is a reproducible synthetic research project, not investment advice or an
empirical evaluation of a real exchange. The simulator uses only the Python
standard library.

## Symbols and equations

| Symbol | Plain-language meaning |
|---|---|
| `s` | Current observed midpoint price |
| `q` | Signed market-maker inventory in lots; positive is long |
| `t` | Current elapsed simulation time |
| `T` | End of the simulation horizon |
| `sigma` | Price volatility per square root of time |
| `gamma` | Inventory-risk aversion |
| `k` | Exponential decay of fill intensity with quote distance |
| `A` | Fill intensity at zero quote distance |
| `d` | Quote's distance from the midpoint, in price units |
| `lambda(d)` | Expected fill rate at distance `d` |
| `r` | Reservation price: the midpoint adjusted for inventory risk |
| `Z` | A standard normal random draw |
| `dt` | Length of one simulation step |
| `mu` | Drift, or expected price change per unit time |
| `mu_hat` | Drift estimated from past observed midpoint returns |
| `x_i` | The `i`th observed price return in a volatility estimate |
| `n` | Number of returns or seed-level outcomes in a statistic |
| `SE` | Standard error: estimated uncertainty of a parameter or mean |
| `CI` | Confidence interval; here a normal-approximation 95% interval |
| `L` | Optional absolute inventory limit |
| `f` | Optional fee per market-maker lot filled |
| `ell` | Optional latency in simulation steps |
| `cash` | Cash balance after signed trade values and fees |

The idealized policy is implemented by `reservation_price` and `total_spread`
in [lob_sim/model.py](lob_sim/model.py):

```text
r = s - q*gamma*sigma^2*(T-t)
total spread = gamma*sigma^2*(T-t) + (2/gamma)*ln(1+gamma/k)
bid = r - total spread/2
ask = r + total spread/2
fill intensity at distance d = A*exp(-k*d)
expected fills in one step = lambda(d)*dt
marked PnL = cash + q*s
```

In plain language, long inventory shifts the reservation price down; the model
then quotes below and above that shifted value. The total spread narrows toward
the end of the horizon. More distant quotes fill less often under the
exponential assumption. `ln` is the natural logarithm, and the number of fills
in a step is sampled from a Poisson distribution with the displayed expected
count. The symmetric comparison instead centers both quotes on `s`, using the
time-average A-S spread. The idealized mid follows Brownian increments
`sigma*sqrt(dt)*Z`; in the full book, public limit, market, and cancel orders
interact through the price-time-priority matching engine.

## Method and reproducibility

- [lob_sim/book.py](lob_sim/book.py): integer-tick limit/market orders,
  price-time priority, partial fills, and cancels.
- [lob_sim/model.py](lob_sim/model.py): idealized A-S and symmetric strategy.
- [lob_sim/estimation.py](lob_sim/estimation.py): past-return volatility
  estimate and Poisson maximum-likelihood fit for `A` and `k`, with
  approximate 95% uncertainty intervals.
- [lob_sim/simulation.py](lob_sim/simulation.py): full order book, seeded
  background flow, estimated strategy, inventory limits, fees, and a
  stale-snapshot latency option.
- [lob_sim/experiments.py](lob_sim/experiments.py): gamma sweep, market-regime
  comparisons, confidence intervals, and SVG diagnostics.

The market-maker fill count comes only from matching-engine `Fill` events. The
fill-curve model is used for estimation and the idealized benchmark, not to
manufacture full-book fills. In the estimated strategy, sigma uses preceding
public midpoint returns; `A` and `k` use only quote distances, time at risk,
and fill counts from the preceding rolling window. It refits every five steps
from up to 200 prior steps. If a curve is unidentifiable, the result records
the failure and the policy retains its last identifiable estimate or its
configured initial value. The symmetric baseline is centered at the current
public midpoint and uses the same average spread expression.

All run inputs are in [configs/baseline.json](configs/baseline.json). The seed
is an explicit simulator argument; each strategy is run with the same integer
seed within a regime/gamma setting.

```sh
python -m unittest discover -s tests -v
python -m lob_sim.experiments --config configs/baseline.json --seeds 100 --output results
```

The experiment command writes per-metric means, sample standard deviations,
normal-approximation confidence intervals, and fit-failure counts to
[results/summary.csv](results/summary.csv). Paired PnL differences and
deterministic bootstrap intervals are in
[results/paired_summary.csv](results/paired_summary.csv); estimator-use counts
are in [results/estimation_usage.csv](results/estimation_usage.csv). Quote
distance ranges and binned fill-rate observations are in
[results/quote_distance_summary.csv](results/quote_distance_summary.csv) and
[results/fill_curve.csv](results/fill_curve.csv). The command also writes
[results/pnl_by_gamma.svg](results/pnl_by_gamma.svg),
[results/inventory_by_gamma.svg](results/inventory_by_gamma.svg),
[results/fill_curve.svg](results/fill_curve.svg), and a paired trend-policy
comparison on a separate seed range in
[results/trend_modification.csv](results/trend_modification.csv).

## Results

The committed result files use 100 paired seeds per strategy, gamma values
`0.05, 0.1, 0.2`, and five synthetic regimes. The table gives mean PnL
(`mean +/- sample SD`), mean final inventory, and mean fills at `gamma=0.1`.
Units are simulator price units and lots. The estimated strategy's final
fill-curve fit failed its identifiability check in 92-99 of 100 runs across
the regimes; those runs remain included in the results.

| Regime | Strategy | PnL mean +/- SD | Final inventory mean | Fills mean |
|---|---|---:|---:|---:|
| Baseline | Assumed A-S | 28.36 +/- 11.44 | -0.34 | 45.84 |
| Baseline | Estimated A-S | 26.15 +/- 13.51 | -0.57 | 44.83 |
| Baseline | Symmetric | 23.57 +/- 16.77 | -1.94 | 41.08 |
| High volatility | Assumed A-S | 21.87 +/- 22.62 | 0.79 | 60.45 |
| High volatility | Estimated A-S | 50.05 +/- 66.18 | -0.47 | 58.13 |
| High volatility | Symmetric | 20.84 +/- 41.48 | -0.41 | 58.23 |
| Trending | Assumed A-S | 27.13 +/- 11.34 | -2.16 | 47.58 |
| Trending | Estimated A-S | 24.53 +/- 17.18 | -2.74 | 47.40 |
| Trending | Symmetric | 21.44 +/- 18.90 | -3.96 | 43.80 |
| Thin liquidity | Assumed A-S | 48.35 +/- 12.88 | 0.61 | 59.37 |
| Thin liquidity | Estimated A-S | 38.25 +/- 9.70 | 0.71 | 59.85 |
| Thin liquidity | Symmetric | 42.92 +/- 9.49 | 0.62 | 58.48 |
| Informed-flow proxy | Assumed A-S | 28.69 +/- 9.25 | -0.22 | 45.50 |
| Informed-flow proxy | Estimated A-S | 25.62 +/- 13.45 | -0.28 | 45.26 |
| Informed-flow proxy | Symmetric | 25.67 +/- 15.27 | -0.13 | 40.29 |

Paired PnL differences at `gamma=0.1` use 10,000 bootstrap resamples with seed
271828. Values below are mean difference and bootstrap confidence interval.
The CSV also reports the paired standard deviation and normal-approximation
interval. Positive values favor the first-named strategy.

| Regime | Assumed - symmetric | Estimated - assumed | Estimated - symmetric |
|---|---:|---:|---:|
| Baseline | +4.79 [1.50, 8.43] | -2.21 [-4.71, 0.62] | +2.58 [-0.77, 6.60] |
| High volatility | +1.03 [-6.59, 9.48] | +28.18 [15.97, 43.18] | +29.21 [15.24, 46.30] |
| Trending | +5.70 [2.50, 9.17] | -2.61 [-5.44, 0.65] | +3.09 [-0.94, 7.52] |
| Thin liquidity | +5.43 [3.06, 7.98] | -10.11 [-12.52, -7.81] | -4.68 [-6.24, -2.90] |
| Informed-flow proxy | +3.02 [0.28, 5.92] | -3.07 [-5.66, -0.53] | -0.05 [-2.94, 3.04] |

The estimated strategy has the highest mean PnL in the high-volatility regime,
but lower mean PnL than assumed A-S in the other regimes. The paired
intervals show that several differences are uncertain, while the thin
liquidity and informed-flow estimated-versus-assumed comparisons are negative
in these runs. This is not a universal policy ranking.

The estimator audit at `gamma=0.1` reports the mean final volatility estimate
and mean number of quote-decision steps using an estimate versus falling back
to configured values. A and k share the same fitted fill curve, so their
usage counts match.

| Regime | True sigma | Estimated sigma mean +/- SD | Sigma estimated / fallback steps | A and k estimated / fallback steps |
|---|---:|---:|---:|---:|
| Baseline | 2.00 | 1.76 +/- 0.56 | 195 / 5 | 18.25 / 181.75 |
| High volatility | 5.00 | 4.33 +/- 1.73 | 195 / 5 | 35.05 / 164.95 |
| Trending | 2.00 | 2.08 +/- 0.77 | 195 / 5 | 29.60 / 170.40 |
| Thin liquidity | 2.00 | 0.54 +/- 0.70 | 195 / 5 | 9.55 / 190.45 |
| Informed-flow proxy | 2.00 | 1.73 +/- 0.58 | 195 / 5 | 22.55 / 177.45 |

The quote-distance audit aggregates 40,000 observations per regime at
`gamma=0.1`. The median distances are well below the maxima, with many
distinct tick-rounded distances. Pooled exponential fits are diagnostic
summaries, not proof that the fill model is correctly specified.

| Regime | Distance min / median / max | Distinct distances | Pooled fit k |
|---|---:|---:|---:|
| Baseline | 0.005 / 0.655 / 14.160 | 771 | 0.0643 |
| High volatility | 0.005 / 0.735 / 92.345 | 2,224 | 0.0271 |
| Trending | 0.005 / 0.655 / 18.630 | 998 | 0.0520 |
| Thin liquidity | 0.005 / 0.650 / 6.595 | 616 | Not identified |
| Informed-flow proxy | 0.005 / 0.655 / 5.740 | 718 | 0.0860 |

The pooled fit does not remove the poor per-run identification. The idealized
diagnostic and the per-regime binned observations are visualized below; the
full fit parameters and their intervals are in `fill_curve.csv`.

![Mean PnL by risk aversion and regime](results/pnl_by_gamma.svg)

![Mean final inventory by risk aversion and regime](results/inventory_by_gamma.svg)

![Idealized fill-curve fit and full-book identifiability diagnostic](results/fill_curve.svg)

The optional trend-aware policy shifts the quote center by
`estimated drift*(T-t)`, with drift estimated only from past mid returns. On
the 200 fresh paired seeds recorded in `trend_modification.csv` in the
trending regime, its mean PnL was 39.12 versus 27.99 for assumed A-S. The
paired mean difference was +11.14, with interval [+8.52, +13.75]. This is
evidence only for this known synthetic trending regime; it does not establish
a general market-making improvement.

## Limitations

- All results are synthetic. No external market data was downloaded or
  calibrated because the exact source and its terms were not verified.
- Background flow, order sizes, tick size, and market regimes are stylized.
  The informed-flow proxy keys off only the previous midpoint move.
- The book uses a simple queue model, one-lot market-maker quotes, and
  immediate cancels/requotes. The latency option delays the information
  snapshot, not the exchange's message processing.
- Each fill observation is assigned a full time-step of quote exposure even
  if it fills before the step ends. This discrete-time simplification can bias
  the fill-rate fit.
- The estimated exponential fill model ignores queue position, tick rounding,
  cancellations, changing market regimes, and information-driven flow. The
  high fit-failure rate and poor extrapolation are substantive negative
  results, not filtered runs.
- Midpoint volatility is estimated from public-book midpoint returns, which
  can be stale if one public side is empty. The latent fair price and observed
  book midpoint need not agree.
- The core sweep uses 100 seeds and normal-approximation intervals for
  unpaired summaries; paired comparisons additionally report deterministic
  bootstrap intervals. These do not support precise tail-risk claims.
- Fees default to zero in the reported core sweep. Inventory limits and
  latency are implemented but not included in the main reported table.

See [EXPLAIN.md](EXPLAIN.md) for formulas tied to implementation functions,
hand-checkable examples, assumptions, and bug indicators after each build
stage. See [DECISIONS.md](DECISIONS.md) for modeling choices and deferred
questions.
