import tempfile
import unittest
from pathlib import Path

from engine.providers import (
    FredConnector,
    ProviderError,
    TreasuryConnector,
    build_snapshot,
    load_price_csv,
)
from engine.providers.csv_json import load_long_records, metrics_from_records
from engine.providers.models import make_metric, normalize_field
from engine.validation import validate_snapshot


class MetricPrimitiveTests(unittest.TestCase):
    def test_make_metric(self):
        metric = make_metric(3.1, "2026-12-01", "FRED", "percent", "monthly")
        self.assertEqual(metric["value"], 3.1)
        self.assertEqual(metric["observation_date"], "2026-12-01T00:00:00Z")

    def test_missing_value_is_null(self):
        metric = make_metric(".", "2026-12-01", "FRED", "percent", "monthly")
        self.assertIsNone(metric["value"])

    def test_invalid_frequency(self):
        with self.assertRaises(ProviderError):
            make_metric(1, "2026-12-01", "x", "u", "hourly")

    def test_normalize_field(self):
        self.assertEqual(normalize_field("data.macro.us_cpi_yoy"), ["macro", "us_cpi_yoy"])
        self.assertEqual(normalize_field("liquidity.dxy"), ["liquidity", "dxy"])
        with self.assertRaises(ProviderError):
            normalize_field("equities.price")


class CsvImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_metrics_csv_to_snapshot(self):
        path = self.dir / "metrics.csv"
        path.write_text(
            "field,value,date,source,unit,frequency\n"
            "data.macro.us_cpi_yoy,2.9,2026-12-05,FRED,percent,monthly\n"
            "data.liquidity.dxy,103.8,2026-12-18,Market,index,daily\n",
            encoding="utf-8",
        )
        records = load_long_records(path)
        entries = metrics_from_records(records)
        snapshot = build_snapshot(metrics=entries, timestamp="2026-12-18T21:00:00Z", dataset_id="csv_test")
        self.assertEqual(snapshot["data"]["macro"]["us_cpi_yoy"]["value"], 2.9)
        self.assertEqual(snapshot["data"]["liquidity"]["dxy"]["value"], 103.8)
        self.assertEqual(snapshot["dataset_id"], "csv_test")

    def test_price_csv(self):
        path = self.dir / "spy.csv"
        path.write_text(
            "date,open,high,low,close,volume\n"
            "2026-12-17,500,505,499,504,1000000\n"
            "2026-12-18,504,510,503,509,1200000\n",
            encoding="utf-8",
        )
        bars = load_price_csv(path)
        self.assertEqual(len(bars), 2)
        snapshot = build_snapshot(price_history={"SPY": bars}, timestamp="2026-12-18T21:00:00Z")
        self.assertEqual(snapshot["data"]["price_history"]["SPY"][-1]["close"], 509.0)
        self.assertEqual(snapshot["data"]["equities"][0]["ticker"], "SPY")

    def test_price_csv_missing_columns(self):
        path = self.dir / "bad.csv"
        path.write_text("date,value\n2026-12-18,1\n", encoding="utf-8")
        with self.assertRaises(ProviderError):
            load_price_csv(path)


def fred_fetcher(url, params):
    values = [110.0, 109.0, 108.0, 107.0, 106.0, 105.0, 104.0, 103.0, 102.0, 101.0, 100.5, 100.2, 100.0]
    limit = int(params.get("limit", 1))
    return {
        "observations": [
            {"date": f"2026-{month:02d}-01", "value": str(value)}
            for month, value in zip(range(13, 0, -1), values[:limit])
        ]
    }


class FredTests(unittest.TestCase):
    def test_latest(self):
        connector = FredConnector(api_key="test", fetcher=fred_fetcher)
        entry = connector.metric("CPIAUCSL", "data.macro.us_cpi_yoy", "percent", "monthly", "latest")
        self.assertEqual(entry["field"], "data.macro.us_cpi_yoy")
        self.assertAlmostEqual(entry["metric"]["value"], 110.0)

    def test_change(self):
        connector = FredConnector(api_key="test", fetcher=fred_fetcher)
        entry = connector.metric("X", "data.macro.x", "percent", "monthly", "change")
        self.assertAlmostEqual(entry["metric"]["value"], 1.0)

    def test_yoy(self):
        connector = FredConnector(api_key="test", fetcher=fred_fetcher)
        entry = connector.metric("X", "data.macro.x", "percent", "monthly", "yoy")
        self.assertAlmostEqual(entry["metric"]["value"], 10.0)

    def test_quarterly_yoy_uses_five_observations(self):
        def quarterly_fetcher(url, params):
            values = [110.0, 108.0, 106.0, 104.0, 100.0]
            limit = int(params.get("limit", 1))
            return {"observations": [{"date": f"2026-{index:02d}-01", "value": str(value)} for index, value in enumerate(values[:limit])]}

        connector = FredConnector(api_key="test", fetcher=quarterly_fetcher)
        entry = connector.metric("GDPC1", "data.macro.us_gdp_growth", "percent_yoy", "quarterly", "yoy")
        self.assertAlmostEqual(entry["metric"]["value"], 10.0)

    def test_missing_key(self):
        connector = FredConnector(api_key=None, fetcher=fred_fetcher)
        connector.api_key = None
        with self.assertRaises(ProviderError):
            connector.metric("X", "data.macro.x")

    def test_history_is_ascending(self):
        connector = FredConnector(api_key="test", fetcher=fred_fetcher)
        values = connector.history("X", 5)
        self.assertEqual(values, [106.0, 107.0, 108.0, 109.0, 110.0])

    def test_collect(self):
        connector = FredConnector(api_key="test", fetcher=fred_fetcher)
        entries = connector.collect(
            [
                {"field": "data.macro.us_cpi_yoy", "id": "X", "unit": "percent", "frequency": "monthly", "transform": "yoy"},
                {"field": "data.liquidity.dxy", "id": "Y", "unit": "index", "frequency": "daily"},
            ]
        )
        self.assertEqual(len(entries), 2)


def treasury_fetcher(url, params):
    return {"data": [{"record_date": "2026-12-18", "close_today_bal": "812345"}]}


class TreasuryTests(unittest.TestCase):
    def test_tga(self):
        connector = TreasuryConnector(fetcher=treasury_fetcher)
        entries = connector.collect()
        self.assertEqual(entries[0]["field"], "data.liquidity.treasury_general_account")
        self.assertAlmostEqual(entries[0]["metric"]["value"], 812345.0)
        self.assertEqual(entries[0]["metric"]["unit"], "USD_millions")

    def test_bad_response(self):
        connector = TreasuryConnector(fetcher=lambda url, params: {"data": []})
        with self.assertRaises(ProviderError):
            connector.collect()


class BuilderHistoryTests(unittest.TestCase):
    def test_attaches_history(self):
        snapshot = build_snapshot(
            history={"liquidity": {"dxy": [100, 101.5, 103]}, "bonds": {"us_10y_yield": [4.1, 4.2]}},
            timestamp="2026-12-18T21:00:00Z",
        )
        self.assertEqual(snapshot["data"]["liquidity"]["history"]["dxy"], [100.0, 101.5, 103.0])
        self.assertEqual(snapshot["data"]["bonds"]["history"]["us_10y_yield"], [4.1, 4.2])


class BuilderValidationTests(unittest.TestCase):
    def test_partial_snapshot_validates_partial(self):
        snapshot = build_snapshot(
            metrics=[
                {
                    "field": "data.macro.us_cpi_yoy",
                    "metric": make_metric(2.9, "2026-12-05", "FRED", "percent", "monthly"),
                }
            ],
            timestamp="2026-12-18T21:00:00Z",
            dataset_id="partial",
        )
        result = validate_snapshot(snapshot, now="2026-12-19T00:00:00Z")
        self.assertIn(result.gate, {"PARTIAL", "FAIL"})


if __name__ == "__main__":
    unittest.main()