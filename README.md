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

All run inputs are in [configs/baseline.json](configs/baseline.json). It
specifies the initial price 100, horizon 1, step 0.005, volatility 2, risk
aversion 0.1, decay 1.5, and intensity 140. The seed is an explicit simulator
argument; each strategy is run with the same integer seed within a
regime/gamma setting.

```sh
python -m unittest discover -s tests -v
python -m lob_sim.experiments --config configs/baseline.json --seeds 20 --output results
```

The experiment command writes the full per-metric means, sample standard
deviations, approximate 95% confidence intervals for the means, estimator
uncertainty summaries, and fit-failure counts to
[results/summary.csv](results/summary.csv). It also writes figures, raw
binned-fill diagnostics, and a separate fresh-seed trend comparison.

## Results

The committed result files are from 20 seeds per strategy, gamma
`0.05, 0.1, 0.2`, and five synthetic regimes. The table gives mean PnL
(`mean +/- sample SD`), mean final inventory, and mean fills at `gamma=0.1`.
Units are simulator price units and lots. See the CSV for the 95% confidence
intervals and exact values.

| Regime | Strategy | PnL mean +/- SD | Final inventory mean | Fills mean |
|---|---|---:|---:|---:|
| Baseline | Assumed A-S | 28.77 +/- 10.95 | -0.55 | 45.45 |
| Baseline | Estimated A-S | 25.64 +/- 11.82 | -1.45 | 44.75 |
| Baseline | Symmetric | 23.63 +/- 12.74 | 0.05 | 39.65 |
| High volatility | Assumed A-S | 19.29 +/- 17.89 | 2.40 | 58.20 |
| High volatility | Estimated A-S | 39.85 +/- 30.96 | -0.65 | 58.15 |
| High volatility | Symmetric | 19.30 +/- 41.22 | -0.20 | 59.80 |
| Trending | Assumed A-S | 27.04 +/- 12.48 | -1.50 | 48.30 |
| Trending | Estimated A-S | 21.33 +/- 15.56 | -2.70 | 46.60 |
| Trending | Symmetric | 22.10 +/- 18.80 | -4.05 | 44.45 |
| Thin liquidity | Assumed A-S | 48.39 +/- 11.98 | 0.90 | 59.50 |
| Thin liquidity | Estimated A-S | 35.84 +/- 10.73 | 0.00 | 58.00 |
| Thin liquidity | Symmetric | 42.77 +/- 8.71 | -1.00 | 57.00 |
| Informed-flow proxy | Assumed A-S | 28.61 +/- 10.86 | -0.70 | 45.00 |
| Informed-flow proxy | Estimated A-S | 22.34 +/- 13.22 | -0.85 | 44.45 |
| Informed-flow proxy | Symmetric | 25.36 +/- 17.59 | 0.80 | 42.60 |

The main result is not that one policy universally wins. The estimated policy
had higher mean PnL in the high-volatility setting but lower mean PnL than the
assumed-parameter policy in the baseline, trend, thin-liquidity, and
informed-flow settings. The estimated strategy's PnL intervals overlap the
assumed strategy's in several cases, so those mean differences alone are not
proof of a robust advantage. Estimated fill-decay fits failed their
identifiability check in 18-20 of 20 runs in these settings. The pooled
full-book fit also could not distinguish a positive decay from zero. The
synthetic idealized data does recover the known curve (`A=139.60`, `k=1.499`
from true `A=140`, `k=1.5`), which helps isolate the issue: the exponential
assumption is much cleaner in the idealized setup than in this order book.

![Mean PnL by risk aversion and regime](results/pnl_by_gamma.svg)

![Mean final inventory by risk aversion and regime](results/inventory_by_gamma.svg)

![Idealized fill-curve fit and full-book identifiability diagnostic](results/fill_curve.svg)

The optional trend-aware policy shifts the quote center by
`estimated drift*(T-t)`, with drift estimated only from past mid returns. On
200 fresh paired seeds (10000-10199) in the trending regime, its mean PnL was
39.12 versus 27.99 for assumed A-S. The paired mean difference was +11.14,
with 95% interval [+8.52, +13.75]. This is evidence only for this known
synthetic trending regime; it does not establish a general market-making
improvement.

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
- Confidence intervals use a normal approximation over seeds; 20 seeds are
  enough for an initial comparison, not for precise tail-risk claims.
- Fees default to zero in the reported core sweep. Inventory limits and
  latency are implemented but not included in the main reported table.

See [EXPLAIN.md](EXPLAIN.md) for formulas tied to implementation functions,
hand-checkable examples, assumptions, and bug indicators after each build
stage. See [DECISIONS.md](DECISIONS.md) for modeling choices and deferred
questions.
