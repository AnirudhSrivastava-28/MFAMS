# Avellaneda-Stoikov limit-order-book study

A reproducible, standard-library Python study of how well the
Avellaneda-Stoikov (A-S, 2008) market-making model holds up in a simulated
limit order book when its volatility and fill-rate assumptions are estimated
from past data instead of assumed, and when market conditions change. It
includes a price-time-priority matching engine, an idealized A-S benchmark, a
full order-book simulation, past-data-only estimators, and paired experiments
over five synthetic market regimes.

**Main findings (100 paired seeds, gamma = 0.1).**
Assumed-parameter A-S beats a symmetric-quote control in four of five regimes;
in high volatility the difference is not established. The exponential fill
curve is recovered cleanly in the idealized setup (`A = 139.6`, `k = 1.499`
against true `140` and `1.5`) but is **not identified in the full book**: the
fit failed its check in 92-99 of 100 runs per regime. So "estimated A-S" is
mostly estimated volatility with fallback fill parameters. It earns clearly more
PnL than assumed A-S only in high volatility, where assumed sigma is too low,
and clearly less in thin liquidity, where estimated sigma is far too low
(0.54 against a true 2.00). All results are synthetic.

## How to run

```sh
python -m unittest discover -s tests -v
python -m lob_sim.experiments --config configs/baseline.json --seeds 100 --output results
```

Python 3 standard library only. The tests run in under a second and the full
experiment takes about a minute on two cores. Every run is determined by the
config file and integer seeds, and rerunning the command reproduces every file in
`results/` exactly.

| Output | Contents |
|---|---|
| [summary.csv](results/summary.csv) | Mean, SD and 95% interval for PnL, final inventory and fills, per regime, gamma and strategy |
| [paired_summary.csv](results/paired_summary.csv) | Per-seed PnL differences between strategies, with normal and bootstrap intervals |
| [estimation_usage.csv](results/estimation_usage.csv) | True vs estimated sigma, and steps using fitted vs fallback parameters |
| [quote_distance_summary.csv](results/quote_distance_summary.csv) | Quote-distance range and pooled fit status per regime |
| [fill_curve.csv](results/fill_curve.csv) | Binned fills per unit exposure vs distance, and fitted curves |
| [trend_modification.csv](results/trend_modification.csv) | Paired comparison of the trend-aware policy on fresh seeds |
| `*.svg` in `results/` | PnL and inventory by gamma, and the fill-curve diagnostic |

## Results

Setup: 100 paired seeds per strategy (the same integer seed for every strategy
in a regime and gamma), gamma in `0.05, 0.1, 0.2`, and five regimes. Tables
show `gamma = 0.1`; the CSVs have all gammas. Units are simulator price units
and lots.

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

### Paired PnL differences

Per-seed differences, with mean and 95% bootstrap interval (10,000
resamples, bootstrap seed 271828). Positive values favor the first-named
strategy. An interval that includes zero means the difference is **not
established**. The CSV also has the paired SD and normal-approximation
intervals, which agree closely.

| Regime | Assumed - symmetric | Estimated - assumed | Estimated - symmetric |
|---|---:|---:|---:|
| Baseline | +4.79 [1.50, 8.43] | -2.21 [-4.71, 0.62] | +2.58 [-0.77, 6.60] |
| High volatility | +1.03 [-6.59, 9.48] | +28.18 [15.97, 43.18] | +29.21 [15.24, 46.30] |
| Trending | +5.70 [2.50, 9.17] | -2.61 [-5.44, 0.65] | +3.09 [-0.94, 7.52] |
| Thin liquidity | +5.43 [3.06, 7.98] | -10.11 [-12.52, -7.81] | -4.68 [-6.24, -2.90] |
| Informed-flow proxy | +3.02 [0.28, 5.92] | -3.07 [-5.66, -0.53] | -0.05 [-2.94, 3.04] |

Reading the table:

- Assumed A-S beats symmetric in baseline, trending, thin-liquidity and
  informed-flow regimes. In high volatility that difference is not established.
- Estimated beats assumed only in high volatility. It is behind assumed in
  thin liquidity and informed flow, and the baseline and trending gaps are not
  established.
- Estimated vs symmetric is not established in baseline, trending and informed
  flow. In high volatility estimated is ahead; in thin liquidity it is behind.
- High-volatility PnL is very spread out (estimated: SD 66.18 on a mean of
  50.05), so single-run outcomes vary a lot even though the paired interval is
  clearly positive.
- This is not a universal ranking of policies.

### How much of "estimated A-S" is estimated

Sigma is re-estimated every 5 steps from the preceding 200 steps of public
midpoint returns. The fill curve `(A, k)` is refit on the same schedule; when
a fit fails its identifiability check, the policy keeps its last identified
values or the configured ones. Mean steps per run (200 quoting steps) at
`gamma = 0.1`:

| Regime | True sigma | Estimated sigma, mean +/- SD | Sigma estimated / fallback steps | A and k estimated / fallback steps |
|---|---:|---:|---:|---:|
| Baseline | 2.00 | 1.76 +/- 0.56 | 195 / 5 | 18.25 / 181.75 |
| High volatility | 5.00 | 4.33 +/- 1.73 | 195 / 5 | 35.05 / 164.95 |
| Trending | 2.00 | 2.08 +/- 0.77 | 195 / 5 | 29.60 / 170.40 |
| Thin liquidity | 2.00 | 0.54 +/- 0.70 | 195 / 5 | 9.55 / 190.45 |
| Informed-flow proxy | 2.00 | 1.73 +/- 0.58 | 195 / 5 | 22.55 / 177.45 |

The fill-curve parameters are fitted in only about 5-18% of quoting steps, so
the estimated policy mostly differs from the assumed one through sigma. The
sigma estimate uses the public book midpoint, not the latent fair price; it is
biased low in every regime but trending, and badly so in thin liquidity.

### Why the fill-curve fit fails in the full book

What the data show:

- Quote distances do vary: at `gamma = 0.1` there are 616-2,224 distinct
  distances per regime, with medians around 0.65-0.74 and maxima of 5.7-92.3.
  So a lack of variation in quote distance is not the explanation.
- Pooling all quote observations per regime gives `A` of about 23-30 and `k`
  of about 0.03-0.09 (baseline: `A = 23.5`, `k = 0.064`), against the assumed
  `A = 140` and `k = 1.5` and the idealized fit of `A = 139.6`, `k = 1.499`.
  In the full book the fill rate is far below the assumed level and nearly flat
  in distance. In thin liquidity the pooled fit does not identify a decay at all.
- Each run has only about 40-60 fills in total, so a single run's two-parameter
  fit is weakly determined and usually fails its identifiability check.

The data do not show why the fill rate is so flat in distance. Plausible but
untested explanations are that market orders sweep through the book whatever
the exact quote distance, and that queue position matters. The fill-curve
diagnostic is in [fill_curve.csv](results/fill_curve.csv).

![Idealized fill-curve fit and full-book identifiability diagnostic](results/fill_curve.svg)

![Mean PnL by risk aversion and regime](results/pnl_by_gamma.svg)

![Mean final inventory by risk aversion and regime](results/inventory_by_gamma.svg)

### Seed count and a drift-aware modification

An earlier 20-seed run gave the same picture. Assumed A-S was ahead of symmetric
in baseline, trending, thin-liquidity and informed-flow regimes, and estimated
A-S was ahead only in high volatility. The estimated-vs-symmetric ordering in the
trending and informed-flow regimes differed between the 20- and 100-seed runs,
and the 100-seed paired intervals show those differences are not established.

The optional trend-aware policy shifts the quote center by
`estimated drift * (T - t)`, with drift estimated only from past midpoint
returns. On 200 fresh paired seeds (10000-10199) in the trending regime, its
mean PnL was 39.12 versus 27.99 for assumed A-S; the paired mean difference was
+11.14 with 95% interval [8.52, 13.75]. This is evidence only for this known
synthetic trend, not for a general improvement.

## Core ideas

The idealized A-S policy quotes around a *reservation price* that shifts with
inventory, with a spread that depends on risk and on how fast fills fall off as
quotes move away from the mid price:

```text
r            = s - q * gamma * sigma^2 * (T - t)
total spread = gamma * sigma^2 * (T - t) + (2 / gamma) * ln(1 + gamma / k)
bid, ask     = r -/+ total spread / 2
fill rate at distance d:  lambda(d) = A * exp(-k * d)
marked PnL   = cash + q * s
```

- **Reservation price `r`:** holding long inventory (`q > 0`) moves both quotes
  down, making a sell more likely and reducing the position. Short inventory
  moves them up.
- **Spread:** the first term pays for price risk and shrinks as the horizon
  ends; the second depends on how quickly fills decay with distance.
- **Fills:** quotes farther from the mid fill less often, exponentially in
  distance under this model.
- **Control:** the symmetric strategy centers quotes on the mid and uses the
  time-averaged A-S spread.

<details>
<summary>Symbol table</summary>

| Symbol | Meaning |
|---|---|
| `s` | Current observed midpoint price |
| `q` | Signed inventory in lots; positive is long |
| `t`, `T` | Elapsed time and end of the horizon |
| `sigma` | Price volatility per square root of time |
| `gamma` | Inventory-risk aversion |
| `k` | Decay of fill intensity with quote distance |
| `A` | Fill intensity at zero quote distance |
| `d` | Quote distance from the midpoint |
| `lambda(d)` | Expected fill rate at distance `d` |
| `r` | Reservation price |
| `Z` | Standard normal draw |
| `dt` | Length of one simulation step |
| `mu`, `mu_hat` | True drift, and drift estimated from past returns |
| `x_i` | The `i`th observed return in a volatility estimate |
| `n` | Number of returns or seeds in a statistic |
| `SE`, `CI` | Standard error; 95% confidence interval |
| `L`, `f`, `ell` | Optional inventory limit, fee per lot, latency in steps |
| `cash` | Cash after signed trade values and fees |

</details>

## Method

- [lob_sim/book.py](lob_sim/book.py): integer-tick limit and market orders,
  price-time priority, partial fills, cancels.
- [lob_sim/model.py](lob_sim/model.py): idealized A-S and symmetric strategies.
- [lob_sim/estimation.py](lob_sim/estimation.py): past-return volatility
  estimate and Poisson maximum-likelihood fit for `A` and `k`, with approximate
  95% intervals.
- [lob_sim/simulation.py](lob_sim/simulation.py): full order book, seeded
  background flow, strategies, inventory limits, fees and a latency option.
- [lob_sim/experiments.py](lob_sim/experiments.py): gamma sweep, regimes,
  paired comparisons, diagnostics and figures.

Market-maker fills come only from matching-engine `Fill` events; the fill-curve
model is used only for the idealized benchmark and for estimation. Estimates
use only data from before the current quote. Run inputs are in
[configs/baseline.json](configs/baseline.json): initial price 100, horizon 1,
step 0.005, sigma 2, gamma 0.1, `k = 1.5`, `A = 140`. The five regimes change
volatility, drift, order-flow rates, or flow direction. Modeling choices are in
[DECISIONS.md](DECISIONS.md).

## Limitations

- All results are synthetic. No external market data was used because no
  source and terms were verified.
- Background flow, order sizes, tick size and regimes are stylized. The
  informed-flow proxy keys off only the previous midpoint move.
- The book uses a simple queue model, one-lot market-maker quotes and
  immediate cancel and requote each step. The latency option delays the
  decision information, not exchange message processing.
- Each fill observation gets a full time step of exposure even if it fills
  earlier, which can bias the fill-rate fit.
- The exponential fill model ignores queue position, tick rounding,
  cancellations, changing regimes and information-driven flow. The high fit
  failure rate is a substantive negative result, not a filtered one.
- The sigma estimate uses the public midpoint, which can be stale when one
  side of the book is empty and need not match the latent fair price. In thin
  liquidity it is strongly biased low.
- Intervals are over 100 seeds. Unpaired intervals use a normal approximation;
  paired ones also report a bootstrap. Neither supports tail-risk claims.
- Fees, inventory limits and latency are implemented and tested but are not
  part of the reported results.

## Technical notes

**1. Matching engine** (`OrderBook`). Prices and quantities are positive
integers (ticks and lots). An incoming order matches the best opposing price
first, then oldest-first (FIFO) within a price; any remainder of a limit order
joins the back of its queue. Assumes one instrument, no hidden orders and no
self-trade prevention. *Check:* with sells of 2 lots at 101 then 2 lots at 102,
a 3-lot market buy fills 2 lots at 101 and 1 lot at 102.

**2. Idealized benchmark** (`simulate_ideal`). The mid moves by
`sigma * sqrt(dt) * Z`; each side's fills in a step are Poisson with mean
`A * exp(-k * d) * dt`. The control uses the average spread
`gamma * sigma^2 * T / 2 + (2 / gamma) * ln(1 + gamma / k)`. Assumes continuous
prices and independent buy and sell fill arrivals. *Check:* with `q = 3`,
`s = 100`, `gamma = 0.1`, `sigma = 2` and `T - t = 0.5`,
`r = 100 - 3 * 0.1 * 4 * 0.5 = 99.4`. With `k = 1.5` and `T - t = 1`, the total
spread is `0.4 + 20 * ln(1.0667) = 1.69`.

**3. Full book** (`simulate_book`). The book starts with 2 lots at each of
three levels per side. Each step the market maker cancels and reposts one-lot
quotes, passive relative to the observed mid and the opposing best price.
Public limit orders, market orders and cancels then arrive as Poisson flows.
The latent fair price has drift `mu * dt` plus `sigma * sqrt(dt) * Z`, but
the policy sees only the midpoint of the public book. Assumes simplified flow
and no intrastep requoting. *Check:* a one-lot fill of the maker's 100.00 bid
changes cash by -100 and inventory by +1; at a mark of 100.10 that lot is worth
+0.10. The same seed and config reproduce the same result.

**4. Estimation.** Volatility is `sqrt(variance / dt)` of past midpoint
returns, with standard error `sigma / sqrt(2 * (n - 1))`. The fill curve is a
Poisson maximum-likelihood fit of fill counts as
`count_i ~ Poisson(exposure_i * A * exp(-k * d_i))`, with intervals from the
observed information. A fit is rejected as unidentified if its 95% interval for
`k` includes zero, or if the fit diverges or is degenerate. Assumes independent Poisson counts and a
correctly specified exponential shape, which the full book violates. *Check:*
at distance zero the fitted expected count over one unit of exposure is `A`.

**5. Experiments.** Every strategy is run on the same integer seeds in each
regime and gamma. Reported are mean, sample SD, and mean +/- `1.96 * SD /
sqrt(n)`. Paired differences use per-seed PnL differences with a bootstrap
interval. The regimes are baseline; high volatility (sigma 5); positive drift;
thin limit liquidity; and flow correlated with the previous observed price
move. *Check:* the high-volatility regime should show a higher estimated sigma
than baseline.

**Extensions.** An inventory limit `L` stops posting the side that would exceed
it. A fee `f` is deducted per lot, so a fee run has the same fills as a zero-fee
run with PnL lower by exactly `f` times fills. Latency `ell` makes the quote use
decision information from `ell` steps earlier. The trend-aware policy adds
`mu_hat * (T - t)` to the reservation price. *Check:* a constant past return of
+0.01 per 0.005 step gives `mu_hat = 2` and shifts the center up by 2 at
`T - t = 1`.
