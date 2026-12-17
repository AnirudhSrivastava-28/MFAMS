"""Price-time-priority matching engine with integer tick prices."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from enum import Enum


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"

    @property
    def opposite(self) -> "Side":
        return Side.SELL if self is Side.BUY else Side.BUY


@dataclass
class Order:
    order_id: int
    owner: str
    side: Side
    price: int
    quantity: int
    timestamp: int


@dataclass(frozen=True)
class Fill:
    maker_id: int
    maker: str
    taker: str
    side: Side
    price: int
    quantity: int


class OrderBook:
    """A single-instrument continuous double auction.

    Orders at each price are FIFO. A crossing incoming limit order executes
    against the best prices first and rests only if quantity remains.
    """

    def __init__(self) -> None:
        self._levels: dict[Side, dict[int, deque[Order]]] = {
            Side.BUY: defaultdict(deque),
            Side.SELL: defaultdict(deque),
        }
        self._orders: dict[int, Order] = {}
        self._next_id = 1
        self._clock = 0

    @property
    def best_bid(self) -> int | None:
        prices = [p for p, q in self._levels[Side.BUY].items() if q]
        return max(prices) if prices else None

    @property
    def best_ask(self) -> int | None:
        prices = [p for p, q in self._levels[Side.SELL].items() if q]
        return min(prices) if prices else None

    def order(self, order_id: int) -> Order | None:
        return self._orders.get(order_id)

    def orders(self, owner: str | None = None) -> list[Order]:
        orders = list(self._orders.values())
        return sorted(
            (o for o in orders if owner is None or o.owner == owner),
            key=lambda o: o.timestamp,
        )

    def submit_limit(
        self, owner: str, side: Side, price: int, quantity: int
    ) -> tuple[int, list[Fill]]:
        self._validate(price, quantity)
        order_id = self._new_id()
        incoming = Order(order_id, owner, side, price, quantity, self._clock)
        self._clock += 1
        fills = self._match(incoming, limit_price=price)
        if incoming.quantity:
            self._rest(incoming)
        return order_id, fills

    def submit_market(
        self, owner: str, side: Side, quantity: int
    ) -> list[Fill]:
        if quantity <= 0:
            raise ValueError("quantity must be a positive integer")
        incoming = Order(self._new_id(), owner, side, 0, quantity, self._clock)
        self._clock += 1
        return self._match(incoming, limit_price=None)

    def cancel(self, order_id: int, quantity: int | None = None) -> int:
        """Cancel up to quantity lots; omit quantity to cancel the whole order."""
        if quantity is not None and quantity <= 0:
            raise ValueError("cancel quantity must be positive")
        order = self._orders.get(order_id)
        if order is None:
            return 0
        amount = order.quantity if quantity is None else quantity
        cancelled = min(amount, order.quantity)
        order.quantity -= cancelled
        if order.quantity == 0:
            del self._orders[order_id]
            queue = self._levels[order.side][order.price]
            queue.remove(order)
            if not queue:
                del self._levels[order.side][order.price]
        return cancelled

    def _new_id(self) -> int:
        order_id = self._next_id
        self._next_id += 1
        return order_id

    @staticmethod
    def _validate(price: int, quantity: int) -> None:
        if not isinstance(price, int) or price <= 0:
            raise ValueError("price must be a positive integer tick")
        if not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("quantity must be a positive integer")

    def _rest(self, order: Order) -> None:
        self._levels[order.side][order.price].append(order)
        self._orders[order.order_id] = order

    def _match(self, incoming: Order, limit_price: int | None) -> list[Fill]:
        fills: list[Fill] = []
        opposite = incoming.side.opposite
        while incoming.quantity:
            levels = self._levels[opposite]
            prices = [p for p, q in levels.items() if q]
            if not prices:
                break
            price = min(prices) if opposite is Side.SELL else max(prices)
            if limit_price is not None:
                crosses = (
                    price <= limit_price
                    if incoming.side is Side.BUY
                    else price >= limit_price
                )
                if not crosses:
                    break
            resting = levels[price][0]
            quantity = min(incoming.quantity, resting.quantity)
            fills.append(
                Fill(
                    maker_id=resting.order_id,
                    maker=resting.owner,
                    taker=incoming.owner,
                    side=resting.side,
                    price=price,
                    quantity=quantity,
                )
            )
            incoming.quantity -= quantity
            resting.quantity -= quantity
            if resting.quantity == 0:
                levels[price].popleft()
                del self._orders[resting.order_id]
                if not levels[price]:
                    del levels[price]
        return fills
