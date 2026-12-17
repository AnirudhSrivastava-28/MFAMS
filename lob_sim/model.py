"""Idealized Avellaneda-Stoikov and symmetric market-making simulations."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class ASParameters:
    sigma: float = 2.0
    gamma: float = 0.1
    k: float = 1.5
    A: float = 140.0

    def validate(self) -> None:
        if not all(math.isfinite(value) for value in (self.sigma, self.gamma, self.k, self.A)):
            raise ValueError("sigma, gamma, k, and A must be finite")
        if self.sigma <= 0 or self.gamma <= 0 or self.k <= 0 or self.A <= 0:
            raise ValueError("sigma, gamma, k, and A must be positive")


@dataclass(frozen=True)
class IdealResult:
    strategy: str
    pnl: float
    final_inventory: int
    fills: int
    buy_fills: int
    sell_fills: int


def reservation_price(
    mid: float, inventory: int, parameters: ASParameters, time_left: float
) -> float:
    """r = s - q*gamma*sigma^2*(T-t)."""
    return (
        mid
        - inventory
        * parameters.gamma
        * parameters.sigma**2
        * time_left
    )


def total_spread(parameters: ASParameters, time_left: float) -> float:
    """gamma*sigma^2*(T-t) + (2/gamma)*ln(1+gamma/k)."""
    return (
        parameters.gamma * parameters.sigma**2 * time_left
        + (2.0 / parameters.gamma)
        * math.log1p(parameters.gamma / parameters.k)
    )


def average_total_spread(parameters: ASParameters, horizon: float) -> float:
    """Time-average of total_spread over [0, horizon]."""
    return (
        parameters.gamma * parameters.sigma**2 * horizon / 2.0
        + (2.0 / parameters.gamma)
        * math.log1p(parameters.gamma / parameters.k)
    )


def poisson_count(rng: random.Random, mean: float) -> int:
    """Draw a Poisson count exactly by summing small-mean Knuth draws."""
    if mean < 0:
        raise ValueError("Poisson mean cannot be negative")
    if mean == 0:
        return 0
    chunks = math.ceil(mean / 20.0)
    chunk_mean = mean / chunks
    total = 0
    for _ in range(chunks):
        threshold = math.exp(-chunk_mean)
        product = 1.0
        count = 0
        while product > threshold:
            count += 1
            product *= rng.random()
        total += count - 1
    return total


def simulate_ideal(
    *,
    strategy: str,
    parameters: ASParameters = ASParameters(),
    s0: float = 100.0,
    horizon: float = 1.0,
    dt: float = 0.005,
    seed: int = 0,
) -> IdealResult:
    """Simulate idealized Poisson fills and a Brownian mid-price."""
    parameters.validate()
    if strategy not in ("avellaneda_stoikov", "symmetric"):
        raise ValueError("strategy must be avellaneda_stoikov or symmetric")
    if s0 <= 0 or horizon <= 0 or dt <= 0:
        raise ValueError("s0, horizon, and dt must be positive")

    rng = random.Random(seed)
    mid = s0
    inventory = 0
    cash = 0.0
    buy_fills = 0
    sell_fills = 0
    steps = math.ceil(horizon / dt)
    average_spread = average_total_spread(parameters, horizon)

    for step in range(steps):
        time = min(step * dt, horizon)
        step_size = min(dt, horizon - time)
        if step_size <= 0:
            break
        left = horizon - time
        if strategy == "avellaneda_stoikov":
            center = reservation_price(mid, inventory, parameters, left)
            spread = total_spread(parameters, left)
        else:
            center = mid
            spread = average_spread
        bid = center - spread / 2.0
        ask = center + spread / 2.0

        bought = poisson_count(
            rng, parameters.A * math.exp(-parameters.k * (mid - bid)) * step_size
        )
        sold = poisson_count(
            rng, parameters.A * math.exp(-parameters.k * (ask - mid)) * step_size
        )
        inventory += bought - sold
        cash -= bought * bid
        cash += sold * ask
        buy_fills += bought
        sell_fills += sold

        mid += parameters.sigma * math.sqrt(step_size) * rng.gauss(0.0, 1.0)

    return IdealResult(
        strategy=strategy,
        pnl=cash + inventory * mid - 0.0 * s0,
        final_inventory=inventory,
        fills=buy_fills + sell_fills,
        buy_fills=buy_fills,
        sell_fills=sell_fills,
    )
