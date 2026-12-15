# Open decisions and choices

- **Instrument and units:** use one instrument and integer ticks in the matching
  engine. The stochastic model uses price units and converts prices to ticks only
  when it enters the order book.
- **Unfilled market quantity:** discard it rather than inventing liquidity. The
  book reports the unfilled amount to callers.
- **Tooling:** use Python's standard library and `unittest`; avoid dependencies
  unless a feature cannot reasonably be implemented without one.
- **Dataset calibration:** do not claim empirical calibration without a
  verifiable free dataset and compatible terms. This remains an open stretch goal.
