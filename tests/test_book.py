import unittest

from mfams.book import OrderBook, Side


class OrderBookTests(unittest.TestCase):
    def test_price_then_time_priority(self):
        book = OrderBook()
        book.limit(Side.SELL, 102, 2, order_id="older")
        book.limit(Side.SELL, 101, 1, order_id="better")
        book.limit(Side.SELL, 102, 3, order_id="newer")

        result = book.market(Side.BUY, 4)

        self.assertEqual([(trade.price, trade.quantity, trade.maker_id) for trade in result.trades],
                         [(101, 1, "better"), (102, 2, "older"), (102, 1, "newer")])
        self.assertEqual(book.best_ask, 102)
        self.assertEqual(book.quantity_at(Side.SELL, 102), 2)

    def test_limit_order_crosses_and_rests_remainder(self):
        book = OrderBook()
        book.limit(Side.SELL, 100, 2, order_id="ask")

        result = book.limit(Side.BUY, 100, 5, order_id="bid")

        self.assertEqual(result.filled, 2)
        self.assertEqual(result.remaining, 3)
        self.assertEqual(book.best_bid, 100)
        self.assertIsNone(book.best_ask)

    def test_partial_cancel_and_full_cancel(self):
        book = OrderBook()
        book.limit(Side.BUY, 99, 5, order_id="bid")

        self.assertEqual(book.cancel("bid", 2), 2)
        self.assertEqual(book.quantity_at(Side.BUY, 99), 3)
        self.assertEqual(book.cancel("bid"), 3)
        self.assertIsNone(book.best_bid)
        self.assertEqual(book.cancel("missing"), 0)

    def test_market_order_does_not_rest_unfilled_quantity(self):
        book = OrderBook()
        result = book.market(Side.BUY, 3)
        self.assertEqual((result.filled, result.remaining), (0, 3))
        self.assertIsNone(book.best_bid)

    def test_tick_prices_and_quantities_are_validated(self):
        book = OrderBook()
        with self.assertRaises(TypeError):
            book.limit(Side.BUY, 100.5, 1)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            book.limit(Side.BUY, 100, 0)


if __name__ == "__main__":
    unittest.main()
