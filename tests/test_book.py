import unittest

from lob_sim.book import OrderBook, Side


class OrderBookTests(unittest.TestCase):
    def setUp(self):
        self.book = OrderBook()

    def test_price_then_time_priority(self):
        first, _ = self.book.submit_limit("first", Side.SELL, 102, 2)
        second, _ = self.book.submit_limit("second", Side.SELL, 101, 2)
        third, _ = self.book.submit_limit("third", Side.SELL, 101, 2)
        fills = self.book.submit_market("buyer", Side.BUY, 3)
        self.assertEqual(
            [(f.maker_id, f.price, f.quantity) for f in fills],
            [(second, 101, 2), (third, 101, 1)],
        )
        self.assertIsNotNone(self.book.order(first))
        self.assertEqual(self.book.order(third).quantity, 1)

    def test_crossing_limit_partial_fill_and_remainder_rests(self):
        self.book.submit_limit("seller", Side.SELL, 101, 2)
        order_id, fills = self.book.submit_limit("buyer", Side.BUY, 102, 3)
        self.assertEqual([(f.price, f.quantity) for f in fills], [(101, 2)])
        self.assertEqual(self.book.order(order_id).price, 102)
        self.assertEqual(self.book.order(order_id).quantity, 1)
        self.assertEqual(self.book.best_bid, 102)

    def test_non_crossing_limit_and_partial_cancel(self):
        order_id, fills = self.book.submit_limit("seller", Side.SELL, 105, 5)
        self.assertEqual(fills, [])
        self.assertEqual(self.book.cancel(order_id, 2), 2)
        self.assertEqual(self.book.order(order_id).quantity, 3)
        self.assertEqual(self.book.cancel(order_id), 3)
        self.assertIsNone(self.book.order(order_id))

    def test_invalid_prices_quantities_and_cancel(self):
        for price in (0, -1):
            with self.assertRaises(ValueError):
                self.book.submit_limit("x", Side.BUY, price, 1)
        with self.assertRaises(ValueError):
            self.book.submit_limit("x", Side.BUY, 100.5, 1)
        with self.assertRaises(ValueError):
            self.book.submit_market("x", Side.BUY, 0)
        with self.assertRaises(ValueError):
            self.book.cancel(123, 0)


if __name__ == "__main__":
    unittest.main()
