import copy
import json
import tempfile
import unittest
from pathlib import Path

from engine.ledger import RecommendationLedger, backfill, performance_summary

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def load(name):
    with (SAMPLE_DIR / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def make_snapshot(base, timestamp, factor):
    snapshot = copy.deepcopy(base)
    snapshot["timestamp"] = timestamp
    for section in ("macro", "bonds", "liquidity", "commodities"):
        for metric in snapshot["data"][section].values():
            if isinstance(metric, dict) and "value" in metric:
                metric["observation_date"] = timestamp
                metric["release_date"] = timestamp
    for entry in snapshot["data"]["equities"]:
        price = entry.get("price")
        if isinstance(price, dict) and isinstance(price.get("value"), (int, float)):
            price["value"] = round(price["value"] * factor, 2)
            price["observation_date"] = timestamp
            price["release_date"] = timestamp
    for bars in snapshot["data"]["price_history"].values():
        for bar in bars:
            for field in ("open", "high", "low", "close"):
                if field in bar:
                    bar[field] = round(bar[field] * factor, 2)
    for signal in snapshot["data"].get("signals", []):
        reference = signal.get("reference_price")
        if isinstance(reference, dict) and isinstance(reference.get("value"), (int, float)):
            reference["value"] = round(reference["value"] * factor, 2)
    return snapshot


class BackfillTests(unittest.TestCase):
    def test_backfill_chronological_without_hindsight(self):
        base = load("market_snapshot_sample.json")
        portfolio = load("portfolio_sample.json")
        trade = load("proposed_trade_sample.json")
        first = make_snapshot(base, "2026-12-17T21:00:00Z", 1.00)
        second = make_snapshot(base, "2026-12-18T21:00:00Z", 1.05)
        third = make_snapshot(base, "2026-12-19T21:00:00Z", 1.02)

        with tempfile.TemporaryDirectory() as directory:
            ledger = RecommendationLedger(directory)
            summary = backfill(ledger, [third, first, second], portfolio, trade)
            self.assertEqual(summary["snapshots"], 3)
            self.assertGreaterEqual(summary["recorded"], 3)
            self.assertGreaterEqual(summary["evaluated"], 1)
            cycles = summary["cycles"]
            self.assertEqual(cycles[0]["evaluated"], 0)
            self.assertGreaterEqual(cycles[1]["evaluated"], 1)
            timestamps = [cycle["timestamp"] for cycle in cycles]
            self.assertEqual(timestamps, sorted(timestamps))
            self.assertGreaterEqual(len(ledger.outcomes()), 1)
            performance = performance_summary(ledger)
            self.assertGreaterEqual(performance["closed_trades"], 1)


if __name__ == "__main__":
    unittest.main()