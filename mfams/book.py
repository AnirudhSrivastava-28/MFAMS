"""Price-time-priority matching engine using integer tick prices."""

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
    order_id: str
    owner: str
    side: Side
    price: int
    quantity: int
    sequence: int


@dataclass(frozen=True)
class Trade:
    price: int
    quantity: int
    maker_id: str
    taker_id: str
    maker_owner: str
    taker_owner: str


@dataclass(frozen=True)
class OrderResult:
    order_id: str
    filled: int
    remaining: int
    trades: tuple[Trade, ...]


class OrderBook:
    """A single-instrument continuous book; prices are integer ticks."""

    def __init__(self) -> None:
        self._levels: dict[Side, dict[int, deque[Order]]] = {
            Side.BUY: defaultdict(deque),
            Side.SELL: defaultdict(deque),
        }
        self._orders: dict[str, Order] = {}
        self._sequence = 0
        self._next_id = 0
        self.last_trades: list[Trade] = []

    @property
    def best_bid(self) -> int | None:
        levels = self._levels[Side.BUY]
        return max(levels) if levels else None

    @property
    def best_ask(self) -> int | None:
        levels = self._levels[Side.SELL]
        return min(levels) if levels else None

    def quantity_at(self, side: Side, price: int) -> int:
        return sum(order.quantity for order in self._levels[side].get(price, ()))

    def limit(
        self,
        side: Side,
        price: int,
        quantity: int,
        *,
        owner: str = "external",
        order_id: str | None = None,
    ) -> OrderResult:
        self._validate(side, price, quantity)
        order_id = self._id(order_id)
        incoming = Order(order_id, owner, side, price, quantity, self._sequence)
        self._sequence += 1
        trades = self._match(incoming, market=False)
        if incoming.quantity:
            self._levels[side][price].append(incoming)
            self._orders[order_id] = incoming
        return OrderResult(order_id, quantity - incoming.quantity, incoming.quantity, tuple(trades))

    def market(
        self,
        side: Side,
        quantity: int,
        *,
        owner: str = "external",
        order_id: str | None = None,
    ) -> OrderResult:
        self._validate(side, 0, quantity)
        order_id = self._id(order_id)
        incoming = Order(order_id, owner, side, 0, quantity, self._sequence)
        self._sequence += 1
        trades = self._match(incoming, market=True)
        return OrderResult(order_id, quantity - incoming.quantity, incoming.quantity, tuple(trades))

    def cancel(self, order_id: str, quantity: int | None = None) -> int:
        """Cancel up to quantity; return canceled quantity. Empty orders are removed."""
        order = self._orders.get(order_id)
        if order is None:
            return 0
        canceled = order.quantity if quantity is None else min(max(quantity, 0), order.quantity)
        order.quantity -= canceled
        if order.quantity == 0:
            self._orders.pop(order_id, None)
            level = self._levels[order.side][order.price]
            self._levels[order.side][order.price] = deque(item for item in level if item.order_id != order_id)
            if not self._levels[order.side][order.price]:
                del self._levels[order.side][order.price]
        return canceled

    def _match(self, incoming: Order, *, market: bool) -> list[Trade]:
        trades: list[Trade] = []
        levels = self._levels[incoming.side.opposite]
        while incoming.quantity and levels:
            price = min(levels) if incoming.side is Side.BUY else max(levels)
            crosses = market or (
                price <= incoming.price if incoming.side is Side.BUY else price >= incoming.price
            )
            if not crosses:
                break
            queue = levels[price]
            resting = queue[0]
            traded = min(incoming.quantity, resting.quantity)
            trades.append(
                Trade(price, traded, resting.order_id, incoming.order_id, resting.owner, incoming.owner)
            )
            incoming.quantity -= traded
            resting.quantity -= traded
            if resting.quantity == 0:
                queue.popleft()
                self._orders.pop(resting.order_id, None)
                if not queue:
                    del levels[price]
        self.last_trades = trades
        return trades

    def _id(self, order_id: str | None) -> str:
        if order_id is None:
            self._next_id += 1
            order_id = f"order-{self._next_id}"
        if order_id in self._orders:
            raise ValueError(f"duplicate live order id: {order_id}")
        return order_id

    @staticmethod
    def _validate(side: Side, price: int, quantity: int) -> None:
        if not isinstance(side, Side):
            raise TypeError("side must be a Side")
        if not isinstance(price, int) or isinstance(price, bool):
            raise TypeError("price must be an integer number of ticks")
        if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
            raise ValueError("quantity must be a positive integer")
        if price < 0:
            raise ValueError("price must be non-negative")
