import json
import tempfile
import unittest
from pathlib import Path

from engine.ledger import (
    RecommendationLedger,
    build_recommendations,
    evaluate_recommendations,
    performance_summary,
)


def snapshot():
    return {
        "dataset_id": "test_snapshot",
        "timestamp": "2026-12-18T21:00:00Z",
        "data": {
            "price_history": {
                "SPY": [{"date": "2026-12-17", "close": 500.0}, {"date": "2026-12-18", "close": 505.0}],
                "QQQ": [{"date": "2026-12-17", "close": 99.0}, {"date": "2026-12-18", "close": 100.0}],
            }
        },
    }


def decision(direction="BUY"):
    return {
        "market_regime": "risk_on",
        "decision": direction,
        "confidence": 0.7,
        "reasoning_summary": ["test reasoning"],
        "opportunities": [
            {
                "asset": "QQQ",
                "ticker": "QQQ",
                "direction": direction,
                "horizon": "medium_term",
                "reference_price": 100.0,
                "target": 110.0,
                "stop_loss": 95.0,
                "invalidation": ["close below 95"],
            }
        ],
    }


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.ledger = RecommendationLedger(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_build_recommendations(self):
        recommendations = build_recommendations(decision(), snapshot())
        self.assertEqual(len(recommendations), 1)
        rec = recommendations[0]
        self.assertEqual(rec["ticker"], "QQQ")
        self.assertTrue(rec["actionable"])
        self.assertEqual(rec["benchmark"], "SPY")
        self.assertEqual(rec["benchmark_entry_price"], 505.0)

    def test_informational_when_no_opportunity_and_no_trade(self):
        empty = decision("HOLD")
        empty["opportunities"] = []
        recommendations = build_recommendations(empty, snapshot())
        self.assertEqual(len(recommendations), 1)
        self.assertFalse(recommendations[0]["actionable"])
        self.assertEqual(recommendations[0]["status"], "informational")

    def test_benchmark_fallback_is_actionable(self):
        buy = decision()
        buy["opportunities"] = []
        recommendations = build_recommendations(buy, snapshot())
        self.assertEqual(recommendations[0]["ticker"], "SPY")
        self.assertTrue(recommendations[0]["actionable"])
        self.assertEqual(recommendations[0]["entry_reference_price"], 505.0)

    def test_record_and_evaluate(self):
        ids = self.ledger.record_many(build_recommendations(decision(), snapshot()))
        self.assertEqual(len(ids), 1)
        self.assertTrue(self.ledger.recommendations_path.exists())

        outcomes = evaluate_recommendations(self.ledger, {"QQQ": 110.0, "SPY": 530.0})
        self.assertEqual(len(outcomes), 1)
        outcome = outcomes[0]
        self.assertAlmostEqual(outcome["return_pct"], 10.0, places=4)
        self.assertAlmostEqual(outcome["benchmark_return_pct"], (530.0 / 505.0 - 1.0) * 100.0, places=4)
        self.assertAlmostEqual(outcome["alpha_pct"], 10.0 - (530.0 / 505.0 - 1.0) * 100.0, places=4)

    def test_evaluate_is_idempotent(self):
        self.ledger.record_many(build_recommendations(decision(), snapshot()))
        evaluate_recommendations(self.ledger, {"QQQ": 110.0, "SPY": 530.0})
        evaluate_recommendations(self.ledger, {"QQQ": 120.0, "SPY": 540.0})
        self.assertEqual(len(self.ledger.outcomes()), 1)

    def test_recommendations_are_immutable(self):
        self.ledger.record_many(build_recommendations(decision(), snapshot()))
        before = self.ledger.recommendations_path.read_bytes()
        evaluate_recommendations(self.ledger, {"QQQ": 110.0, "SPY": 530.0})
        after = self.ledger.recommendations_path.read_bytes()
        self.assertEqual(before, after)

    def test_sell_direction_return(self):
        self.ledger.record_many(build_recommendations(decision("SELL"), snapshot()))
        outcomes = evaluate_recommendations(self.ledger, {"QQQ": 90.0, "SPY": 505.0})
        self.assertAlmostEqual(outcomes[0]["return_pct"], 10.0, places=4)

    def test_performance_summary(self):
        self.ledger.record_many(build_recommendations(decision(), snapshot()))
        evaluate_recommendations(self.ledger, {"QQQ": 110.0, "SPY": 530.0})
        summary = performance_summary(self.ledger)
        self.assertEqual(summary["closed_trades"], 1)
        self.assertEqual(summary["open_trades"], 0)
        self.assertAlmostEqual(summary["win_rate"], 1.0)
        self.assertAlmostEqual(summary["average_return_pct"], 10.0, places=4)
        self.assertIsNotNone(summary["benchmark_relative_return_pct"])

    def test_jsonl_is_valid(self):
        self.ledger.record_many(build_recommendations(decision(), snapshot()))
        evaluate_recommendations(self.ledger, {"QQQ": 110.0, "SPY": 530.0})
        for path in (self.ledger.recommendations_path, self.ledger.outcomes_path):
            for line in Path(path).read_text(encoding="utf-8").splitlines():
                if line.strip():
                    json.loads(line)


if __name__ == "__main__":
    unittest.main()