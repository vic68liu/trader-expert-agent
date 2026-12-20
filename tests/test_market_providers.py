import unittest

from engine.providers import ProviderError, get_price_provider
from engine.providers.market import StooqConnector, YahooFinanceConnector


def yahoo_fetcher(url, params):
    return {
        "chart": {
            "result": [
                {
                    "timestamp": [1700000000, 1700086400, 1700172800],
                    "indicators": {
                        "quote": [
                            {
                                "open": [100.0, 101.0, 102.0],
                                "high": [101.0, 102.0, 103.0],
                                "low": [99.0, 100.0, 101.0],
                                "close": [100.5, None, 102.5],
                                "volume": [1000, 1100, 1200],
                            }
                        ]
                    },
                }
            ]
        }
    }


def stooq_fetcher(url, params):
    return (
        "Date,Open,High,Low,Close,Volume\n"
        "2026-12-17,500,505,499,504,1000000\n"
        "2026-12-18,504,510,503,509,1200000\n"
    )


class YahooTests(unittest.TestCase):
    def test_parses_chart(self):
        connector = YahooFinanceConnector(fetcher=yahoo_fetcher)
        bars = connector.price_history("SPY")
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[0]["close"], 100.5)
        self.assertEqual(bars[-1]["close"], 102.5)
        self.assertIn("date", bars[0])

    def test_bad_payload(self):
        connector = YahooFinanceConnector(fetcher=lambda url, params: {"chart": {"result": []}})
        with self.assertRaises(ProviderError):
            connector.price_history("SPY")


class StooqTests(unittest.TestCase):
    def test_parses_csv(self):
        connector = StooqConnector(fetcher=stooq_fetcher)
        bars = connector.price_history("spy.us")
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[-1]["close"], 509.0)
        self.assertEqual(bars[-1]["volume"], 1200000.0)

    def test_bad_csv(self):
        connector = StooqConnector(fetcher=lambda url, params: "not a csv")
        with self.assertRaises(ProviderError):
            connector.price_history("spy.us")


class ProviderRegistryTests(unittest.TestCase):
    def test_known_provider(self):
        self.assertIsInstance(get_price_provider("yahoo"), YahooFinanceConnector)
        self.assertIsInstance(get_price_provider("stooq"), StooqConnector)

    def test_unknown_provider(self):
        with self.assertRaises(ProviderError):
            get_price_provider("nope")


if __name__ == "__main__":
    unittest.main()