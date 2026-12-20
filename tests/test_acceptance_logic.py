import copy
import json
import unittest
from pathlib import Path

from engine.agents import bond, equity, macro, technical
from engine.orchestration.pipeline import run_analysis
from engine.validation import validate_snapshot

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "samples" / "market_snapshot_sample.json"


def load_sample():
    with SAMPLE.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def declining_snapshot(price: float = 20.0, days: int = 300) -> dict:
    bars = []
    for index in range(days):
        value = 100.0 - (80.0 * index / (days - 1))
        bars.append(
            {
                "date": f"2026-{1 + index // 28:02d}-{index % 28 + 1:02d}",
                "open": round(value * 1.01, 3),
                "high": round(value * 1.03, 3),
                "low": round(value * 0.98, 3),
                "close": round(value, 3),
                "volume": 1_000_000,
            }
        )
    return {
        "dataset_id": "declining",
        "timestamp": "2026-12-18T21:00:00Z",
        "data": {
            "equities": [{"ticker": "TEST", "asset_type": "etf", "price": {"value": price}}],
            "price_history": {"TEST": bars},
        },
    }


class AcceptanceLogicTests(unittest.TestCase):
    def test_t02_implausible_gdp_reduces_confidence(self):
        snapshot = copy.deepcopy(load_sample())
        snapshot["data"]["macro"]["us_gdp_growth"]["value"] = 8.04
        snapshot["data"]["macro"]["us_gdp_growth"]["observation_date"] = "2026-12-01T00:00:00Z"
        report = macro.analyze(snapshot)
        self.assertEqual(report["gdp_check"], "implausible")
        self.assertLessEqual(report["confidence"], 0.70)
        self.assertTrue(any("nominal vs real" in item for item in report["limitations"]))

    def test_t03_unknown_security_is_insufficient(self):
        snapshot = {
            "dataset_id": "unknown_security",
            "timestamp": "2026-12-18T21:00:00Z",
            "data": {"equities": [{"ticker": "000877", "asset_type": "fund"}], "price_history": {}},
        }
        report = equity.analyze(snapshot)
        self.assertEqual(report["status"], "insufficient_data")
        self.assertIsNone(report["fundamental_score"])
        self.assertEqual(report["assets"][0]["evidence"], "insufficient")

    def test_t05_t06_bearish_technical_has_no_contradictory_buy(self):
        report = technical.analyze(declining_snapshot())
        asset = report["assets"][0]
        self.assertEqual(asset["trend"]["daily"], "strong_bearish")
        self.assertTrue(any("Avoid new long" in item for item in asset["entry_conditions"]))
        self.assertFalse(any("pullback" in item for item in asset["entry_conditions"]))
        self.assertFalse(any("MA200" in item for item in asset["exit_conditions"]))
        self.assertTrue(any("oversold" in note for note in asset.get("notes", [])))

    def test_t11_missing_bond_inputs_lower_evidence(self):
        snapshot = {
            "dataset_id": "bond_partial",
            "timestamp": "2026-12-18T21:00:00Z",
            "data": {
                "bonds": {
                    "us_2y_yield": {"value": 4.81},
                    "us_10y_yield": {"value": 4.99},
                    "us_30y_yield": {"value": 5.38},
                }
            },
        }
        report = bond.analyze(snapshot)
        self.assertTrue(any("breakeven or TIPS" in item for item in report["limitations"]))
        self.assertEqual(report["inflation_expectations"]["assessment"], "unknown")

    def test_t13_mixed_daily_dates_flagged(self):
        snapshot = copy.deepcopy(load_sample())
        snapshot["data"]["liquidity"]["usd_broad_index"]["observation_date"] = "2026-12-01T00:00:00Z"
        result = validate_snapshot(snapshot)
        codes = {issue.code for issue in result.issues}
        self.assertIn("timestamp_inconsistency", codes)
        self.assertLess(result.components["timestamp"], 1.0)

    def test_t14_poor_equity_evidence_blocks_buy(self):
        snapshot = copy.deepcopy(load_sample())
        snapshot["data"].pop("fundamentals", None)
        result = run_analysis(
            snapshot,
            json.load(open(SAMPLE.parent / "portfolio_sample.json", encoding="utf-8")),
            json.load(open(SAMPLE.parent / "proposed_trade_sample.json", encoding="utf-8")),
        )
        decision = result["decision"]
        self.assertIn("equity", decision["excluded_dimensions"])
        self.assertNotIn(decision["decision"], {"BUY", "STRONG_BUY"})


if __name__ == "__main__":
    unittest.main()