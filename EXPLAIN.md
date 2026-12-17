# Explain the simulator

This file is extended after each requested build step. Symbols are defined here
and in the README; formulas are connected to the implementing functions.

## 1. Matching engine

Built `OrderBook` in `lob_sim/book.py`. Prices and quantities are positive
integers: one price unit is one tick and one quantity unit is one lot. A limit
order matches the best opposing price while it crosses, then any remainder
joins the end of its price-level queue. Market orders consume the best available
prices. `cancel` removes all or part of a resting order; a missing order is a
no-op. Each `Fill` identifies the resting maker, incoming taker, execution
price, and quantity.

The engine applies price priority first (lowest ask / highest bid), then FIFO
time priority at the same price. For example, with sell orders of 2 lots at
101 ticks followed by 2 lots at 102 ticks, a 3-lot market buy fills the first
101-tick order for 2 and the next best order for 1. Tests cover this example,
same-price FIFO, crossing/remainder behavior, partial cancellation, and invalid
inputs. A failure of this example or a changed book quantity after a partial
fill would suggest a matching bug.

Assumptions: a single instrument, no hidden orders, no self-trade prevention,
and no exchange-specific order types.

## 2. Idealized Avellaneda-Stoikov benchmark

`lob_sim/model.py` implements the baseline in `simulate_ideal`. The mid-price
`s` starts at 100 and moves by `sigma*sqrt(dt)*Z`, where `Z` is a standard
normal random draw; here `sigma=2`, horizon `T=1`, and `dt=0.005`. Inventory
`q` is signed lots (positive means long), `t` is elapsed time, `gamma=0.1`
measures inventory aversion, `k=1.5` controls how quickly fills decay with
quote distance `d`, and `A=140` is the fill intensity at zero distance.

`reservation_price` computes `r = s - q*gamma*sigma^2*(T-t)`: a long position
lowers both quotes to encourage selling, and a short position raises them.
`total_spread` computes `gamma*sigma^2*(T-t) +
(2/gamma)*ln(1+gamma/k)`. The A-S bid/ask are `r +/- total_spread/2`.
Each side's fill count in a time step is Poisson with mean
`A*exp(-k*d)*dt`; `poisson_count` samples that count. Cash changes by signed
quote value, and marked PnL is final cash plus final inventory times final mid.

The symmetric control centers quotes on the mid, not `r`. Its constant total
spread is `average_total_spread`, the time average of the A-S total spread:
`gamma*sigma^2*T/2 + (2/gamma)*ln(1+gamma/k)`. It uses the same fill process.
For example, with `q=3`, `s=100`, and `T-t=0.5`, `r=99.4`; this can be checked
directly from the formula. If the reservation price rises for a positive `q`,
or the average spread does not lie between its initial and terminal values,
the implementation is suspect.

Tests check the literal equations and seed reproducibility. Assumptions are
continuous prices and independent buy/sell fill arrivals conditional on
current quotes; this is deliberately not yet a real order book.

## 3. Full order-book simulation

`SimulationConfig` is the run configuration and is loaded from JSON by
`SimulationConfig.from_json`; `configs/baseline.json` supplies the reproducible
defaults. `simulate_book` starts with three public bid and ask levels, then each
time step cancels and reposts the market maker's one-lot quotes. Prices are
rounded to integer ticks. The quote is constrained to be passive relative to
the current observed midpoint and opposing best price.

The regime supplies Poisson rates for public limit orders, market orders, and
cancels. Limit orders choose a side, a price within ten ticks of the latent
fair price, and one to three lots. Market orders consume the book. Every fill
reported as belonging to a resting market-maker order changes its signed
inventory and cash in `_maker_fill`; thus full-book fills are generated only
by `OrderBook`, not by the exponential fill formula. The latent fair price has
drift `mu*dt` plus `sigma*sqrt(dt)*Z`, while the policy observes the midpoint of the external book, excluding its own
quotes. `mu` is the configured drift and `Z` is standard normal.

For example, one fill of the market maker's resting 100.00 bid for one lot
changes cash by -100 and inventory by +1; if the marked midpoint is 100.10,
that lot contributes +0.10 to marked PnL. Seed 41 with the same config must
produce the same result. An order-book run reporting fills without changing
cash/inventory, or changing on an identical seed/config, suggests a bug.

Assumptions: one instrument, one-lot market-maker quotes, simplified public
flow, no intrastep quote updates, and cancel/requote each time step. If one
public side is empty, the last public midpoint is retained. The observed
midpoint can be stale or discontinuous and differs from the latent fair price.

## 4. Past-data-only estimation

`estimate_sigma` uses only historical midpoint returns. For returns `x_i` over
interval `dt`, it computes the centered sample variance and estimates
`sigma = sqrt(variance/dt)`. Its uncertainty is the approximate standard error
`sigma/sqrt(2*(n-1))`, with a normal 95% interval. `estimate_fill_curve` fits
the Poisson model `count_i ~ Poisson(exposure_i*A*exp(-k*d_i))` by maximum
likelihood. Here `d_i` is observed quote distance from the midpoint,
`exposure_i` is time at risk, `count_i` is the matching-engine fill count,
`A` is the fitted zero-distance rate, and `k` is the fitted decay. The inverse
observed-information matrix gives approximate standard errors and intervals.

During `simulate_book(strategy="estimated")`, the policy updates from
observations and returns accumulated before its current quote; it never uses
future data. If a fill fit cannot be identified, the standalone estimator raises a specific
identifiability error; the simulation records that failure in its result and
continues with the last identifiable estimates (or the configured initial
values). This is reported rather than silently presented as a successful fit.
The tests use known
Brownian volatility and a known exponential Poisson curve. A hand-checkable
fill-model example is that at distance zero the fitted expected count over
one unit of exposure is `A`; if its curve does not decrease with distance for
positive `k`, a sign or fit bug is likely.

Limitations: the exponential curve's confidence intervals assume independent
Poisson observations and a correctly specified exponential shape. In the full
book, queue position, cancellations, tick rounding, inventory-dependent quote
distances, and market-order size all violate that simple observation model.
The estimated curve therefore diagnoses misspecification rather than proving
the assumptions hold.

Each active quote is assigned a full `dt` of exposure even if it fills partway
through that step. This coarse discrete-time approximation can bias fill-rate
estimates; the pooled full-book diagnostic reports the resulting
identifiability problem rather than hiding it.

## 5. Experiments

`lob_sim/experiments.py` sweeps `gamma` over 0.05, 0.1, and 0.2 for the
assumed-parameter policy, the past-only estimated policy, and a symmetric
control. It repeats the same integer seeds across those strategies for each
setting, then summarizes marked PnL, final inventory, and fill counts. For each
metric it reports the arithmetic mean, sample standard deviation, and
mean +/- `1.96*sample_std/sqrt(n)` interval. These intervals are approximate
95% confidence intervals for the mean, not prediction intervals for a future
run. The runner also records how many estimated fill fits failed
identifiability and the mean of any available parameter estimates.

`REGIMES` defines the baseline, higher volatility, positive drift, thin limit
liquidity, and flow correlated with the previous observed price move. For
example, `high_volatility` changes only the fair-price diffusion scale from 2
to 5; if its reported estimated sigma does not tend upward relative to
baseline over many seeds, check the price/return sampling or sigma estimator.
The trend signal is based only on the previous observed midpoint return, never
the next increment. This is a toy informed-flow proxy, not a model of real
private information.

Run with `python -m lob_sim.experiments --config configs/baseline.json --seeds
20`. The CSV contains means, standard deviations, intervals, estimator
availability, and failure counts; the SVG figures plot means and 95% intervals.
Results are not analytically guaranteed to favor any policy. The short-run
tests verify output metrics and statistics, not profitability.

## a. Inventory limits, fees, and latency

`SimulationConfig` optionally sets `inventory_limit=L`,
`maker_fee_per_lot=f`, and `latency_steps=ell`. When current signed inventory
`q` reaches `+L`, the simulator does not post a buy quote; at `-L`, it does not
post a sell quote. Since each quote is one lot, the limit is respected without
overshoot. `_maker_fill` deducts `f` from cash for every executed lot, so
net marked PnL is gross marked PnL minus total fees. For example, a one-lot buy
at 100.00 with a 0.01 fee changes cash by -100.01. A fee run and a zero-fee run
with the same seed should have identical fills, with PnL differing by exactly
`fee * fills`; otherwise fee accounting is wrong.

Latency is a deliberately small stale-information model: a decision made
`ell` steps ago is used for the current quote, while the simulator still
applies a current-book passive-price guard. No quote is active for the first
`ell` steps. This is not a full network/exchange message queue. Inventory-limit,
fee, and latency behavior have focused tests.

## b. Rolling re-estimation

For the estimated policy, `simulate_book` re-estimates every
`reestimate_every_steps` (default 5) from up to `estimation_window_steps`
(default 200) prior returns and the corresponding latest quote exposures.
Returns before the current quote are the only sigma inputs. Fill-curve fits
use at most two side observations per window step and retain uncertainty from
the current rolling fit. A failed fit remains visible in
`fill_fit_failure`; the policy keeps its last identifiable fit or its initial
configured values. With a 0.005 step, the defaults mean 1 second of history
and 0.025 seconds between refits. If results at a step depend on later
observations, the estimator has a lookahead bug.

## c. Drift-aware quote-center modification

The `trend_aware` policy uses the same spread and inventory reservation as the
assumed-parameter A-S policy, then shifts the reservation center by
`mu_hat*(T-t)`. `mu_hat` is the arithmetic mean of up to the latest 100
observed midpoint returns divided by `dt`; it is estimated before quoting and
never uses the upcoming price increment. This is a minimal linear forecast
correction for a persistent trend, not a general replacement for A-S.

`run_trend_comparison` tests the change only in the trending regime, with
fresh seeds starting at 10000 by default. It reports both policies and the
paired PnL difference (trend-aware minus assumed) with a 95% confidence
interval. A positive point estimate alone is not sufficient evidence of
improvement; if that interval includes zero, the improvement is inconclusive,
and if it is below zero the modification regresses on this experiment.
Hand-check: a constant observed return of +0.01 per 0.005 step gives
`mu_hat=2` price units per time unit and shifts the initial center upward by
2 when one full time unit remains. If the policy shifts downward for those
positive past returns, the signal sign is wrong.

## d. External order-book data calibration

Not implemented. No dataset was downloaded or used. The repository does not
yet have a verified record for an exact public dataset source and its terms,
so adding calibration now would violate the requested source/terms check.
The synthetic results must not be interpreted as empirical market findings.
