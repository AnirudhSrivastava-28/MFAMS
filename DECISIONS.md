# Decisions and open questions

## Decisions

- Use only the Python standard library. That keeps the research simulator
  reproducible without dependency installation.
- The book models one instrument, integer tick prices, one-lot market-maker
  quotes, and simple public order flow; this is intentionally a small study
  environment rather than an exchange simulator.
- Use the public external-book midpoint for the policy and PnL mark. If one
  public side is empty, retain the previous observed midpoint rather than
  leaking the latent fair price or including the market maker's own quote.
- Pair runs by using each same integer seed for every strategy in a given
  regime/gamma setting. Report means, sample standard deviations, and
  normal-approximation confidence intervals for the mean.
- Fit fill rates with Poisson maximum likelihood. Report failed/unbounded fits
  explicitly; do not silently substitute a successful-looking estimate.
- Re-estimate on the latest 200 time steps every 5 time steps by default. These
  settings are configurable in the run JSON.
- Test the drift-aware change with fresh seeds starting at 10000 and report the
  paired PnL difference, including an interval; do not assume it helps.
- Latency means stale quote-decision information plus a passive-price guard;
  it does not model exchange message queues or delayed cancellation.

## Open decisions and disposition

- **Dataset calibration:** deferred. No external data is bundled because this
  checkout has no verified source/terms record. The synthetic simulator should
  remain independently runnable; add dataset calibration only after verifying
  the exact source, license/terms, schema, and redistribution restrictions.
- **Confidence intervals:** the reported PnL intervals use a normal
  approximation across seeds. If seed counts are increased materially, a
  paired bootstrap interval may be preferable, but no dependency is added for
  this initial research version.
- **Informed flow:** the informed regime uses sign of the preceding observed
  midpoint move as a simple directional signal. It is not intended as a
  realistic model of private information or strategic order splitting.
