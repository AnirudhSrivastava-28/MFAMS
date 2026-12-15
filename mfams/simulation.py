"""Idealized A-S and full-book simulations with seeded random streams."""

from __future__ import annotations

import json
import math
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .book import OrderBook, Side
from .estimation import FillObservation, estimate_sigma, fit_fill_curve


@dataclass(frozen=True)
class SimConfig:
    s0: float = 100.0
    horizon: float = 1.0
    sigma: float = 2.0
    dt: float = 0.005
    gamma: float = 0.1
    k: float = 1.5
    A: float = 140.0
    tick_size: float = 0.01
    inventory_limit: int | None = None
    fee_per_unit: float = 0.0
    latency_steps: int = 0
    rolling_estimation: bool = False
    drift: float = 0.0
    scenario: str = "base"
    informed_fraction: float = 0.0

    @classmethod
    def from_json(cls, path: str | Path) -> "SimConfig":
        return cls(**json.loads(Path(path).read_text()))

    def validate(self) -> None:
        if self.s0 <= 0 or self.horizon <= 0 or self.dt <= 0 or self.tick_size <= 0:
            raise ValueError("s0, horizon, dt, and tick_size must be positive")
        if self.sigma < 0 or self.gamma <= 0 or self.k <= 0 or self.A <= 0:
            raise ValueError("sigma must be non-negative; gamma, k, and A must be positive")
        if self.fee_per_unit < 0:
            raise ValueError("fee_per_unit must be non-negative")
        if self.latency_steps < 0:
            raise ValueError("latency_steps must be non-negative")
        if not 0 <= self.informed_fraction <= 1:
            raise ValueError("informed_fraction must be between zero and one")
        if self.inventory_limit is not None and self.inventory_limit < 1:
            raise ValueError("inventory_limit must be positive")

    @property
    def steps(self) -> int:
        return max(1, round(self.horizon / self.dt))


@dataclass
class SimulationResult:
    strategy: str
    seed: int
    pnl: float
    final_inventory: int
    bid_fills: int
    ask_fills: int
    mid_prices: list[float] = field(default_factory=list)
    inventories: list[int] = field(default_factory=list)
    observations: list[FillObservation] = field(default_factory=list)
    estimated_parameters: dict[str, float] = field(default_factory=dict)


def reservation_price(mid: float, inventory: int, config: SimConfig, time: float) -> float:
    """r = s - q*gamma*sigma^2*(T-t), inventory-adjusted fair price."""
    return mid - inventory * config.gamma * config.sigma**2 * max(config.horizon - time, 0.0)


def total_spread(config: SimConfig, time: float) -> float:
    """A-S total spread, including risk and order-arrival terms."""
    remaining = max(config.horizon - time, 0.0)
    return (
        config.gamma * config.sigma**2 * remaining
        + (2.0 / config.gamma) * math.log1p(config.gamma / config.k)
    )


def _poisson(rng: random.Random, rate: float) -> int:
    """Knuth sampler; step arrival means remain well below huge-rate overflow."""
    if not math.isfinite(rate) or rate < 0:
        raise ValueError("Poisson rate must be finite and non-negative")
    if rate < 1e-12:
        return 0
    threshold = math.exp(-rate)
    product = 1.0
    count = 0
    while product > threshold:
        count += 1
        product *= rng.random()
    return count - 1


def simulate_idealized(
    config: SimConfig,
    seed: int,
    strategy: str = "as",
    *,
    estimated: tuple[float, float, float] | None = None,
) -> SimulationResult:
    """Simulate Poisson fills; estimated is (A, k, sigma), from prior data only."""
    config.validate()
    if strategy not in {"as", "symmetric", "informed_guard"}:
        raise ValueError("strategy must be 'as', 'symmetric', or 'informed_guard'")
    rng = random.Random(seed ^ 0x5EED)
    price_rng = random.Random(seed)
    informed_rng = random.Random(seed ^ 0x1F04)
    s, inventory, cash = config.s0, 0, 0.0
    steps = config.steps
    dt = config.horizon / steps
    A, k, sigma = estimated or (config.A, config.k, config.sigma)
    if A <= 0 or k <= 0 or sigma < 0:
        raise ValueError("estimated A and k must be positive; sigma must be non-negative")
    if estimated is not None:
        result_parameters = {"A": A, "k": k, "sigma": sigma}
    else:
        result_parameters = {}
    average_spread = sum(total_spread(config, index * dt) for index in range(steps)) / steps
    result = SimulationResult(strategy, seed, 0.0, 0, 0, 0, [s], [0])
    for index in range(steps):
        time = index * dt
        if (
            config.rolling_estimation and strategy == "as" and estimated is None
            and len(result.observations) >= 40
        ):
            past_returns = [
                after - before for before, after in zip(result.mid_prices, result.mid_prices[1:])
            ]
            try:
                fill_fit = fit_fill_curve(result.observations)
                sigma_fit = estimate_sigma(past_returns, dt)
                if fill_fit.A.value > 0 and fill_fit.k.value > 0:
                    A, k, sigma = fill_fit.A.value, fill_fit.k.value, sigma_fit.value
                    result_parameters = {"A": A, "k": k, "sigma": sigma}
            except ValueError:
                pass
        if strategy != "symmetric":
            center = s - inventory * config.gamma * sigma**2 * max(config.horizon - time, 0.0)
            spread = total_spread(config, time) if not result_parameters else (
                config.gamma * sigma**2 * max(config.horizon - time, 0.0)
                + (2.0 / config.gamma) * math.log1p(config.gamma / k)
            )
            if strategy == "informed_guard" and config.informed_fraction:
                # Analytic distance premium offsets the configured adverse-flow multiplier.
                spread += 2 * math.log1p(4 * config.informed_fraction) / k
        else:
            center, spread = s, average_spread
        bid, ask = center - spread / 2.0, center + spread / 2.0
        bid_distance, ask_distance = s - bid, ask - s
        bid_distance, ask_distance = max(0.0, bid_distance), max(0.0, ask_distance)
        bid_rate, ask_rate = A * math.exp(-k * bid_distance), A * math.exp(-k * ask_distance)
        price_shock = price_rng.gauss(0.0, 1.0)
        next_move = config.drift * dt + config.sigma * math.sqrt(dt) * price_shock
        if config.informed_fraction:
            # A private noisy signal is correlated with, but does not reveal, the
            # next price shock; the market maker never observes this signal.
            signal = 0.7 * price_shock + math.sqrt(1 - 0.7**2) * informed_rng.gauss(0.0, 1.0)
            adverse = 1.0 + 4.0 * config.informed_fraction
            favorable = max(0.05, 1.0 - 0.8 * config.informed_fraction)
            if signal < 0:
                bid_rate *= adverse
                ask_rate *= favorable
            elif signal > 0:
                ask_rate *= adverse
                bid_rate *= favorable
        bid_count = _poisson(rng, bid_rate * dt)
        ask_count = _poisson(rng, ask_rate * dt)
        if config.inventory_limit is not None:
            bid_count = min(bid_count, max(0, config.inventory_limit - inventory))
            ask_count = min(ask_count, max(0, config.inventory_limit + inventory))
        inventory += bid_count - ask_count
        cash -= bid_count * bid
        cash += ask_count * ask
        cash -= config.fee_per_unit * (bid_count + ask_count)
        result.bid_fills += bid_count
        result.ask_fills += ask_count
        result.observations.extend((
            FillObservation(bid_distance, dt, bid_count),
            FillObservation(ask_distance, dt, ask_count),
        ))
        result.inventories.append(inventory)
        s += next_move
        result.mid_prices.append(s)
    result.final_inventory = inventory
    result.pnl = cash + inventory * s
    result.estimated_parameters = result_parameters
    return result


def simulate_full_book(config: SimConfig, seed: int) -> SimulationResult:
    """Background order flow trades against the market maker through OrderBook."""
    config.validate()
    rng = random.Random(seed)
    book = OrderBook()
    tick = config.tick_size
    s = config.s0
    mid_ticks = round(s / tick)
    book.limit(Side.BUY, mid_ticks - 1, 100, owner="background", order_id="seed-bid")
    book.limit(Side.SELL, mid_ticks + 1, 100, owner="background", order_id="seed-ask")
    external_ids = {"seed-bid", "seed-ask"}
    mm_ids: dict[str, Side] = {}
    pending_quotes: dict[int, tuple[int, int]] = {}
    inventory, cash = 0, 0.0
    result = SimulationResult("full_book", seed, 0.0, 0, 0, 0, [s], [0])
    dt = config.horizon / config.steps

    def account(trades) -> None:
        nonlocal inventory, cash
        for trade in trades:
            if trade.maker_owner == "market_maker":
                side = mm_ids.get(trade.maker_id)
            elif trade.taker_owner == "market_maker":
                side = mm_ids.get(trade.taker_id)
            else:
                continue
            if side is None:
                continue
            signed = trade.quantity if side is Side.BUY else -trade.quantity
            inventory += signed
            cash -= signed * trade.price * tick
            cash -= config.fee_per_unit * trade.quantity
            if side is Side.BUY:
                result.bid_fills += trade.quantity
            else:
                result.ask_fills += trade.quantity

    def add_limit(side: Side, price: int, qty: int, owner: str, order_id: str) -> None:
        if owner == "market_maker":
            mm_ids[order_id] = side
        response = book.limit(side, price, qty, owner=owner, order_id=order_id)
        account(response.trades)
        if response.remaining:
            if owner != "market_maker":
                external_ids.add(order_id)
        elif owner == "market_maker":
            mm_ids.pop(order_id, None)

    def replace_market_maker_quotes(bid_tick: int, ask_tick: int, quote_index: int) -> None:
        for order_id in list(mm_ids):
            book.cancel(order_id)
            del mm_ids[order_id]
        if config.inventory_limit is None or inventory < config.inventory_limit:
            add_limit(Side.BUY, bid_tick, 1, "market_maker", f"mm-bid-{quote_index}")
        if config.inventory_limit is None or inventory > -config.inventory_limit:
            add_limit(Side.SELL, ask_tick, 1, "market_maker", f"mm-ask-{quote_index}")

    for index in range(config.steps):
        time = index * dt
        s += config.drift * dt + config.sigma * math.sqrt(dt) * rng.gauss(0.0, 1.0)
        mid_ticks = max(2, round(s / tick))
        result.mid_prices.append(s)
        if index in pending_quotes:
            bid_tick, ask_tick = pending_quotes.pop(index)
            replace_market_maker_quotes(bid_tick, ask_tick, index - config.latency_steps)

        fair = reservation_price(s, inventory, config, time)
        spread = total_spread(config, time)
        bid_tick = max(1, round((fair - spread / 2) / tick))
        ask_tick = max(bid_tick + 1, round((fair + spread / 2) / tick))
        if config.latency_steps:
            pending_quotes[index + config.latency_steps] = (bid_tick, ask_tick)
        else:
            replace_market_maker_quotes(bid_tick, ask_tick, index)

        # Poisson arrivals per step: passive limit orders, market orders, and cancels.
        for arrival in range(_poisson(rng, 35.0 * dt)):
            side = rng.choice((Side.BUY, Side.SELL))
            distance = rng.randint(1, 4)
            price = max(1, mid_ticks - distance) if side is Side.BUY else mid_ticks + distance
            add_limit(side, price, 1, "background", f"limit-{index}-{arrival}-{rng.random()}")
        for arrival in range(_poisson(rng, 30.0 * dt)):
            side = rng.choice((Side.BUY, Side.SELL))
            response = book.market(side, 1, owner="background", order_id=f"market-{index}-{arrival}")
            account(response.trades)
        for order_id in list(external_ids):
            if rng.random() < 1 - math.exp(-0.02 * dt):
                book.cancel(order_id)
                external_ids.discard(order_id)
        result.inventories.append(inventory)

    result.final_inventory = inventory
    result.pnl = cash + inventory * s
    return result
