"""Full-book market-making simulation with reproducible background order flow."""

from __future__ import annotations

import json
import math
import random
from dataclasses import asdict, dataclass
from pathlib import Path

from .book import Fill, OrderBook, Side
from .estimation import (
    Estimate,
    FillCurveEstimate,
    UnidentifiableFitError,
    estimate_fill_curve,
    estimate_sigma,
)
from .model import ASParameters, poisson_count, reservation_price, total_spread

MARKET_MAKER = "market_maker"


@dataclass(frozen=True)
class Regime:
    name: str = "baseline"
    sigma: float = 2.0
    drift: float = 0.0
    limit_rate: float = 70.0
    market_rate: float = 70.0
    cancel_rate: float = 30.0
    informed_strength: float = 0.0


@dataclass(frozen=True)
class SimulationConfig:
    s0: float = 100.0
    horizon: float = 1.0
    dt: float = 0.005
    tick_size: float = 0.01
    gamma: float = 0.1
    assumed_sigma: float = 2.0
    assumed_A: float = 140.0
    assumed_k: float = 1.5
    regime: Regime = Regime()
    inventory_limit: int | None = None
    maker_fee_per_lot: float = 0.0
    latency_steps: int = 0
    estimation_window_steps: int = 200
    reestimate_every_steps: int = 5
    trend_window_steps: int = 100

    @classmethod
    def from_json(cls, path: str | Path) -> "SimulationConfig":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        raw["regime"] = Regime(**raw.get("regime", {}))
        return cls(**raw)

    def to_json(self, path: str | Path) -> None:
        Path(path).write_text(
            json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8"
        )

    def validate(self) -> None:
        numeric_values = (
            self.s0,
            self.horizon,
            self.dt,
            self.tick_size,
            self.gamma,
            self.assumed_sigma,
            self.assumed_A,
            self.assumed_k,
            self.regime.sigma,
            self.regime.drift,
            self.regime.limit_rate,
            self.regime.market_rate,
            self.regime.cancel_rate,
            self.regime.informed_strength,
            self.maker_fee_per_lot,
        )
        if not all(math.isfinite(value) for value in numeric_values):
            raise ValueError("all simulation numeric values must be finite")
        if self.s0 <= 0 or self.horizon <= 0 or self.dt <= 0 or self.tick_size <= 0:
            raise ValueError("prices, horizon, dt, and tick size must be positive")
        if (
            self.gamma <= 0
            or self.assumed_sigma <= 0
            or self.assumed_A <= 0
            or self.assumed_k <= 0
        ):
            raise ValueError("gamma and assumed model parameters must be positive")
        regime = self.regime
        if min(regime.sigma, regime.limit_rate, regime.market_rate) <= 0:
            raise ValueError("regime sigma and flow rates must be positive")
        if regime.cancel_rate < 0 or not 0 <= regime.informed_strength <= 1:
            raise ValueError("cancel rate must be nonnegative and informed strength in [0,1]")
        if self.inventory_limit is not None and self.inventory_limit <= 0:
            raise ValueError("inventory limit must be positive when set")
        if self.maker_fee_per_lot < 0 or self.latency_steps < 0:
            raise ValueError("maker fee and latency steps must be nonnegative")
        if self.estimation_window_steps < 2 or self.reestimate_every_steps < 1:
            raise ValueError("estimation window must be >=2 and interval >=1")
        if self.trend_window_steps < 2:
            raise ValueError("trend window must be at least two steps")


@dataclass(frozen=True)
class BookResult:
    strategy: str
    seed: int
    pnl: float
    final_inventory: int
    fills: int
    buy_fills: int
    sell_fills: int
    fees_paid: float
    estimated_sigma: Estimate | None
    estimated_A: Estimate | None
    estimated_k: Estimate | None
    fill_observations: int
    fill_fit_failure: str | None
    fill_observations_data: tuple[tuple[float, float, int], ...]
    estimated_sigma_used_steps: int
    assumed_sigma_fallback_steps: int
    estimated_A_used_steps: int
    assumed_A_fallback_steps: int
    estimated_k_used_steps: int
    assumed_k_fallback_steps: int


def _maker_fill(
    fills: list[Fill],
    quote_sides: dict[int, Side],
    current_counts: dict[Side, int],
    cash: float,
    inventory: int,
    tick_size: float,
    fee_per_lot: float,
    fees_paid: float,
) -> tuple[float, int, float]:
    for fill in fills:
        side = quote_sides.get(fill.maker_id)
        if fill.maker != MARKET_MAKER or side is None:
            continue
        amount = fill.quantity
        price = fill.price * tick_size
        if side is Side.BUY:
            inventory += amount
            cash -= amount * (price + fee_per_lot)
        else:
            inventory -= amount
            cash += amount * (price - fee_per_lot)
        fees_paid += amount * fee_per_lot
        current_counts[side] += amount
    return cash, inventory, fees_paid


def simulate_book(
    config: SimulationConfig,
    *,
    strategy: str = "assumed",
    seed: int = 0,
) -> BookResult:
    """Run a full-book simulation; all executions are matching-engine fills."""
    config.validate()
    if strategy not in ("assumed", "estimated", "symmetric", "trend_aware"):
        raise ValueError(
            "strategy must be assumed, estimated, symmetric, or trend_aware"
        )
    rng = random.Random(seed)
    regime = config.regime
    book = OrderBook()
    fair = config.s0
    mid = config.s0
    mid_ticks = round(mid / config.tick_size)
    # A compact, transparent initial public book: 2 lots at each of three levels.
    for offset in range(1, 4):
        book.submit_limit("background", Side.BUY, mid_ticks - offset, 2)
        book.submit_limit("background", Side.SELL, mid_ticks + offset, 2)

    inventory = 0
    cash = 0.0
    fees_paid = 0.0
    total_buy_fills = 0
    total_sell_fills = 0
    quote_ids: dict[Side, int] = {}
    quote_sides: dict[int, Side] = {}
    exposure: list[tuple[float, float, int]] = []
    returns: list[float] = []
    past_mid = mid
    last_return = 0.0
    decision_history: list[
        tuple[float, int, float, float, float, float, float, bool, bool]
    ] = []
    steps = math.ceil(config.horizon / config.dt)
    final_sigma: Estimate | None = None
    final_curve: FillCurveEstimate | None = None
    fit_failure: str | None = None
    estimated_sigma_used_steps = 0
    assumed_sigma_fallback_steps = 0
    estimated_curve_used_steps = 0
    assumed_curve_fallback_steps = 0

    for step in range(steps):
        time = min(step * config.dt, config.horizon)
        step_size = min(config.dt, config.horizon - time)
        if step_size <= 0:
            break
        if strategy == "estimated" and step > 0 and step % config.reestimate_every_steps == 0:
            # Estimates at t use only data accumulated through the previous step.
            window_returns = returns[-config.estimation_window_steps :]
            window_exposure = exposure[-2 * config.estimation_window_steps :]
            if len(window_returns) >= 2:
                final_sigma = estimate_sigma(window_returns, config.dt)
            if len(window_exposure) >= 10:
                try:
                    final_curve = estimate_fill_curve(window_exposure)
                    fit_failure = None
                except UnidentifiableFitError as error:
                    fit_failure = str(error)
        sigma = (
            final_sigma.value
            if strategy == "estimated" and final_sigma is not None
            else config.assumed_sigma
        )
        a = (
            final_curve.A.value
            if strategy == "estimated" and final_curve is not None
            else config.assumed_A
        )
        k = (
            final_curve.k.value
            if strategy == "estimated" and final_curve is not None
            else config.assumed_k
        )
        trend_returns = returns[-config.trend_window_steps :]
        drift_estimate = (
            sum(trend_returns) / (len(trend_returns) * config.dt)
            if trend_returns
            else 0.0
        )
        decision_history.append(
            (
                mid,
                inventory,
                time,
                sigma,
                k,
                a,
                drift_estimate,
                final_sigma is not None,
                final_curve is not None,
            )
        )
        for order_id in list(quote_ids.values()):
            book.cancel(order_id)
        quote_ids.clear()
        quote_sides.clear()

        decision_index = step - config.latency_steps
        if decision_index >= 0:
            (
                decision_mid,
                decision_inventory,
                decision_time,
                decision_sigma,
                decision_k,
                decision_a,
                decision_drift,
                decision_sigma_fitted,
                decision_curve_fitted,
            ) = decision_history[decision_index]
        else:
            decision_mid = None
            decision_inventory = inventory
            decision_time = time
            decision_sigma = sigma
            decision_k = k
            decision_a = a
            decision_drift = 0.0
            decision_sigma_fitted = False
            decision_curve_fitted = False

        quote_submitted = False
        if decision_mid is None:
            bid_price = ask_price = None
            quote_fills = []
            distances = {}
        elif strategy == "symmetric":
            center = decision_mid
            average_spread = (
                config.gamma * decision_sigma**2 * config.horizon / 2.0
                + (2.0 / config.gamma) * math.log1p(config.gamma / decision_k)
            )
            spread = average_spread
        else:
            center = reservation_price(
                decision_mid,
                decision_inventory,
                ASParameters(
                    sigma=decision_sigma,
                    gamma=config.gamma,
                    k=decision_k,
                    A=decision_a,
                ),
                config.horizon - decision_time,
            )
            if strategy == "trend_aware":
                center += decision_drift * (config.horizon - decision_time)
            spread = total_spread(
                ASParameters(
                    sigma=decision_sigma,
                    gamma=config.gamma,
                    k=decision_k,
                    A=decision_a,
                ),
                config.horizon - decision_time,
            )
        if decision_mid is not None:
            bid_price = math.floor((center - spread / 2.0) / config.tick_size)
            ask_price = math.ceil((center + spread / 2.0) / config.tick_size)
            current_mid_tick = round(mid / config.tick_size)
            bid_price = min(bid_price, current_mid_tick - 1)
            ask_price = max(ask_price, current_mid_tick + 1)
            if book.best_ask is not None:
                bid_price = min(bid_price, book.best_ask - 1)
            if book.best_bid is not None:
                ask_price = max(ask_price, book.best_bid + 1)
            bid_price = max(1, bid_price)
            ask_price = max(ask_price, bid_price + 1)
            quote_fills = []
            if config.inventory_limit is None or inventory < config.inventory_limit:
                quote_submitted = True
                _, fills_at_bid = book.submit_limit(
                    MARKET_MAKER, Side.BUY, bid_price, 1
                )
                quote_fills.extend(fills_at_bid)
                bid_order = next(
                    (o for o in book.orders(MARKET_MAKER) if o.side is Side.BUY), None
                )
                if bid_order is not None:
                    quote_ids[Side.BUY] = bid_order.order_id
                    quote_sides[bid_order.order_id] = Side.BUY
            if config.inventory_limit is None or inventory > -config.inventory_limit:
                quote_submitted = True
                _, fills_at_ask = book.submit_limit(
                    MARKET_MAKER, Side.SELL, ask_price, 1
                )
                quote_fills.extend(fills_at_ask)
                ask_order = next(
                    (o for o in book.orders(MARKET_MAKER) if o.side is Side.SELL), None
                )
                if ask_order is not None:
                    quote_ids[Side.SELL] = ask_order.order_id
                    quote_sides[ask_order.order_id] = Side.SELL
            distances = {
                Side.BUY: max(0.0, mid - bid_price * config.tick_size),
                Side.SELL: max(0.0, ask_price * config.tick_size - mid),
            }
        else:
            quote_fills = []
        if strategy == "estimated" and quote_submitted:
            if decision_sigma_fitted:
                estimated_sigma_used_steps += 1
            else:
                assumed_sigma_fallback_steps += 1
            if decision_curve_fitted:
                estimated_curve_used_steps += 1
            else:
                assumed_curve_fallback_steps += 1
        counts = {Side.BUY: 0, Side.SELL: 0}
        cash, inventory, fees_paid = _maker_fill(
            quote_fills,
            quote_sides,
            counts,
            cash,
            inventory,
            config.tick_size,
            config.maker_fee_per_lot,
            fees_paid,
        )

        # All public order flow is sampled after our quotes are resting.
        limit_events = poisson_count(rng, regime.limit_rate * step_size)
        for _ in range(limit_events):
            side = Side.BUY if rng.random() < 0.5 else Side.SELL
            fair_tick = round(fair / config.tick_size)
            offset = rng.randint(1, 10)
            price = fair_tick - offset if side is Side.BUY else fair_tick + offset
            _, new_fills = book.submit_limit(
                "background", side, max(1, price), rng.randint(1, 3)
            )
            cash, inventory, fees_paid = _maker_fill(
                new_fills,
                quote_sides,
                counts,
                cash,
                inventory,
                config.tick_size,
                config.maker_fee_per_lot,
                fees_paid,
            )

        signal = 0.0 if last_return == 0 else math.copysign(1.0, last_return)
        buy_rate = regime.market_rate * (1.0 + regime.informed_strength * signal) / 2.0
        sell_rate = regime.market_rate * (1.0 - regime.informed_strength * signal) / 2.0
        for side, rate in ((Side.BUY, buy_rate), (Side.SELL, sell_rate)):
            for _ in range(poisson_count(rng, rate * step_size)):
                new_fills = book.submit_market(
                    "background", side, rng.randint(1, 3)
                )
                cash, inventory, fees_paid = _maker_fill(
                    new_fills,
                    quote_sides,
                    counts,
                    cash,
                    inventory,
                    config.tick_size,
                    config.maker_fee_per_lot,
                    fees_paid,
                )

        cancel_events = poisson_count(rng, regime.cancel_rate * step_size)
        for _ in range(cancel_events):
            external_orders = book.orders()
            external_orders = [o for o in external_orders if o.owner != MARKET_MAKER]
            if not external_orders:
                break
            order = rng.choice(external_orders)
            book.cancel(order.order_id, rng.randint(1, order.quantity))

        for side in (Side.BUY, Side.SELL):
            if side in quote_ids:
                exposure.append((distances[side], step_size, counts[side]))
        total_buy_fills += counts[Side.BUY]
        total_sell_fills += counts[Side.SELL]

        fair += regime.drift * step_size + regime.sigma * math.sqrt(step_size) * rng.gauss(0, 1)
        public_orders = [order for order in book.orders() if order.owner != MARKET_MAKER]
        public_bids = [order.price for order in public_orders if order.side is Side.BUY]
        public_asks = [order.price for order in public_orders if order.side is Side.SELL]
        bid = max(public_bids) if public_bids else None
        ask = min(public_asks) if public_asks else None
        if bid is not None and ask is not None:
            mid = (bid + ask) * config.tick_size / 2.0
        # If one public side is empty, retain the last observable midpoint.
        last_return = mid - past_mid
        returns.append(last_return)
        past_mid = mid

    if strategy == "estimated":
        window_returns = returns[-config.estimation_window_steps :]
        window_exposure = exposure[-2 * config.estimation_window_steps :]
        if len(window_returns) >= 2:
            final_sigma = estimate_sigma(window_returns, config.dt)
        if len(window_exposure) >= 10:
            try:
                final_curve = estimate_fill_curve(window_exposure)
                fit_failure = None
            except UnidentifiableFitError as error:
                fit_failure = str(error)
    pnl = cash + inventory * mid
    return BookResult(
        strategy=strategy,
        seed=seed,
        pnl=pnl,
        final_inventory=inventory,
        fills=total_buy_fills + total_sell_fills,
        buy_fills=total_buy_fills,
        sell_fills=total_sell_fills,
        fees_paid=fees_paid,
        estimated_sigma=final_sigma,
        estimated_A=final_curve.A if final_curve else None,
        estimated_k=final_curve.k if final_curve else None,
        fill_observations=len(exposure),
        fill_fit_failure=fit_failure,
        fill_observations_data=tuple(exposure),
        estimated_sigma_used_steps=estimated_sigma_used_steps,
        assumed_sigma_fallback_steps=assumed_sigma_fallback_steps,
        estimated_A_used_steps=estimated_curve_used_steps,
        assumed_A_fallback_steps=assumed_curve_fallback_steps,
        estimated_k_used_steps=estimated_curve_used_steps,
        assumed_k_fallback_steps=assumed_curve_fallback_steps,
    )
