# Implementation notes and checkable examples

## Step 1 — Matching engine

`mfams/book.py` implements one continuous limit-order book. A price is an integer
number of ticks and quantity is a positive integer. An incoming limit order first
trades against the best eligible opposite-side price, then joins the back of its
price queue if any quantity remains. A market order trades through the available
opposite-side queues and its unfilled remainder is discarded. Cancels can remove
all or part of a resting order.

The order book does not apply a tick-size conversion: callers must explicitly
convert their price into ticks. Trades execute at the resting order's price.

Hand check: add a sell for 2 at tick 101, then a sell for 3 at tick 102. A buy
market order for 4 trades 2 at 101 and 2 at 102; one unit remains at tick 102.
`tests/test_book.py::test_price_then_time_priority` checks the same matching
sequence including price-time ordering.

A bug would be suggested by a worse price filling before a better price, by later
orders at the same price filling before earlier ones, or by the resting quantity
not decreasing by exactly the traded amount. The unit tests cover those cases,
partial cancellation, crossing limits, and non-resting market-order remainder.
