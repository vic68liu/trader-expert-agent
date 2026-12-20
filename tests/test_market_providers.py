import unittest

from engine.providers import (
    AkShareConnector,
    EastmoneyConnector,
    ProviderError,
    SinaConnector,
    get_price_provider,
)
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


class FakeFrame:
    def __init__(self, rows):
        self._rows = rows

    def iterrows(self):
        return iter(list(enumerate(self._rows)))


class FakeAkShare:
    def __init__(self, rows, *, etf=True):
        self.rows = rows
        if etf:
            self.fund_etf_hist_em = self._fetch

    def _fetch(self, **kwargs):
        return FakeFrame(self.rows)


class AkShareTests(unittest.TestCase):
    def test_etf_history(self):
        rows = [
            {"日期": "20261217", "开盘": 2.25, "收盘": 2.27, "最高": 2.28, "最低": 2.24, "成交量": 1000},
            {"日期": "2026-12-18", "开盘": 2.27, "收盘": 2.291, "最高": 2.30, "最低": 2.26, "成交量": 1200},
        ]
        connector = AkShareConnector(module=FakeAkShare(rows))
        bars = connector.price_history("159659", "20230425", "20261218")
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[0]["date"], "2026-12-17")
        self.assertEqual(bars[-1]["date"], "2026-12-18")
        self.assertEqual(bars[-1]["close"], 2.291)

    def test_stock_fallback(self):
        rows = [{"Date": "2026-12-18", "Open": 1.0, "Close": 1.1, "High": 1.2, "Low": 0.9, "Volume": 10}]
        connector = AkShareConnector(module=FakeAkShare(rows, etf=False))
        connector._module.stock_zh_a_hist = connector._module._fetch
        bars = connector.price_history("600000")
        self.assertEqual(bars[0]["close"], 1.1)

    def test_no_supported_function(self):
        connector = AkShareConnector(module=FakeAkShare([], etf=False))
        with self.assertRaises(ProviderError):
            connector.price_history("159659")


def eastmoney_fetcher(url, params):
    return {
        "data": {
            "code": "159659",
            "klines": [
                "2026-12-17,2.25,2.27,2.28,2.24,1000",
                "2026-12-18,2.27,2.291,2.30,2.26,1200",
            ],
        }
    }


class EastmoneyTests(unittest.TestCase):
    def test_parses_klines(self):
        connector = EastmoneyConnector(fetcher=eastmoney_fetcher)
        bars = connector.price_history("159659", "20230425", "20261218")
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[-1]["date"], "2026-12-18")
        self.assertEqual(bars[-1]["close"], 2.291)
        self.assertEqual(bars[-1]["volume"], 1200.0)

    def test_secid(self):
        self.assertEqual(EastmoneyConnector.secid("159659"), "0.159659")
        self.assertEqual(EastmoneyConnector.secid("510300"), "1.510300")

    def test_bad_payload(self):
        connector = EastmoneyConnector(fetcher=lambda url, params: {"data": None})
        with self.assertRaises(ProviderError):
            connector.price_history("159659")


def sina_fetcher(url, params):
    return [
        {"day": "2026-12-16", "open": "3.90", "high": "3.95", "low": "3.88", "close": "3.93", "volume": "1000"},
        {"day": "2026-12-17", "open": "3.93", "high": "3.98", "low": "3.91", "close": "3.96", "volume": "1100"},
        {"day": "2026-12-18", "open": "3.96", "high": "4.01", "low": "3.94", "close": "4.00", "volume": "1200"},
    ]


class SinaTests(unittest.TestCase):
    def test_symbol_prefix(self):
        self.assertEqual(SinaConnector.symbol("510300"), "sh510300")
        self.assertEqual(SinaConnector.symbol("159659"), "sz159659")

    def test_parses_and_filters(self):
        connector = SinaConnector(fetcher=sina_fetcher)
        bars = connector.price_history("510300", "20261217", "20261218")
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[-1]["date"], "2026-12-18")
        self.assertEqual(bars[-1]["close"], 4.0)

    def test_bad_payload(self):
        connector = SinaConnector(fetcher=lambda url, params: {"error": "x"})
        with self.assertRaises(ProviderError):
            connector.price_history("510300")


class ProviderRegistryTests(unittest.TestCase):
    def test_known_provider(self):
        self.assertIsInstance(get_price_provider("yahoo"), YahooFinanceConnector)
        self.assertIsInstance(get_price_provider("stooq"), StooqConnector)
        self.assertIsInstance(get_price_provider("akshare"), AkShareConnector)
        self.assertIsInstance(get_price_provider("eastmoney"), EastmoneyConnector)
        self.assertIsInstance(get_price_provider("sina"), SinaConnector)

    def test_unknown_provider(self):
        with self.assertRaises(ProviderError):
            get_price_provider("nope")


if __name__ == "__main__":
    unittest.main()