import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from engine.onboarding import build_etf_snapshot, default_trade, run_etf

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "samples" / "market_snapshot_sample.json"


def load_sample():
    with SAMPLE.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_prices(path: Path, start: float = 3.0, days: int = 90):
    rows = []
    price = start
    for index in range(days):
        price *= 1.002
        rows.append(
            {
                "date": f"2026-{9 + index // 28:02d}-{index % 28 + 1:02d}",
                "open": round(price * 0.998, 4),
                "high": round(price * 1.005, 4),
                "low": round(price * 0.99, 4),
                "close": round(price, 4),
                "volume": 1_000_000 + index,
            }
        )
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["date", "open", "high", "low", "close", "volume"])
        writer.writeheader()
        writer.writerows(rows)
    return rows


class OnboardingTests(unittest.TestCase):
    def test_build_snapshot_only_target_instrument(self):
        base = load_sample()
        rows = write_prices(Path(tempfile.mkdtemp()) / "510300.csv")
        snapshot = build_etf_snapshot(base, "510300", rows, name="沪深300ETF", sector="broad_market")
        self.assertEqual(len(snapshot["data"]["equities"]), 1)
        self.assertEqual(snapshot["data"]["equities"][0]["ticker"], "510300")
        self.assertEqual(list(snapshot["data"]["price_history"]), ["510300"])
        self.assertEqual(snapshot["data"]["signals"][0]["strategy"], "ma_crossover")
        self.assertIn(snapshot["data"]["signals"][0]["signal"], {"BUY", "SELL", "HOLD"})

    def test_default_trade_is_within_risk_cap(self):
        rows = write_prices(Path(tempfile.mkdtemp()) / "510300.csv")
        trade = default_trade(rows, "510300")
        self.assertEqual(trade["direction"], "BUY")
        self.assertLess(trade["stop_loss"], trade["entry"])
        self.assertGreater(trade["risk_per_trade"], 0)
        self.assertLessEqual(trade["risk_per_trade"], 0.01)

    def test_run_etf_with_confirmed_portfolio_is_not_assumed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prices = root / "510300.csv"
            write_prices(prices)
            summary = run_etf(
                "510300",
                fred_snapshot=str(SAMPLE),
                price_csv=str(prices),
                portfolio={"capital": 1_000_000, "positions": []},
                report_dir=root / "reports",
                db_path=None,
                ledger_dir=root / "ledger",
            )
            result = json.loads(Path(summary["json"]).read_text(encoding="utf-8"))
            self.assertFalse(result["reports"]["risk"]["portfolio_assumed"])
            self.assertNotEqual(result["reports"]["risk"]["risk_decision"], "INSUFFICIENT_DATA")

    def test_run_etf_end_to_end(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prices = root / "510300.csv"
            write_prices(prices)
            summary = run_etf(
                "510300",
                fred_snapshot=str(SAMPLE),
                price_csv=str(prices),
                name="沪深300ETF",
                sector="broad_market",
                report_dir=root / "reports",
                html_out=root / "reports" / "510300.html",
                db_path=root / "ftea.db",
                ledger_dir=root / "ledger",
            )
            self.assertIn(summary["decision"], {"BUY", "HOLD", "WAIT", "REJECT", "INSUFFICIENT_DATA", "STRONG_BUY", "SELL", "STRONG_SELL"})
            self.assertTrue(Path(summary["html"]).exists())
            self.assertTrue(Path(summary["markdown"]).exists())
            self.assertTrue(Path(summary["json"]).exists())
            self.assertTrue(Path(summary["snapshot"]).exists())
            self.assertIsNotNone(summary["run_id"])

            connection = sqlite3.connect(root / "ftea.db")
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM reports").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM ledger_recommendations").fetchone()[0], 1)
            connection.close()


if __name__ == "__main__":
    unittest.main()