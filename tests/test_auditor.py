import unittest

from engine.agents import auditor


def snapshot_with_signal_without_history():
    return {
        "dataset_id": "no_history",
        "timestamp": "2026-12-18T21:00:00Z",
        "data": {
            "equities": [{"ticker": "159659", "price": {"value": 2.291}}],
            "signals": [
                {
                    "ticker": "159659",
                    "signal": "BUY",
                    "strategy": "factor_model_multihorizon",
                    "reference_price": {"value": 2.291},
                }
            ],
        },
    }


class AuditorTests(unittest.TestCase):
    def test_missing_price_history_does_not_crash(self):
        report = auditor.analyze(snapshot_with_signal_without_history())
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["audit_result"], "FAIL")
        self.assertIn("no price history", str(report["signal_validation"]["discrepancies"]))
        self.assertIsNone(report["backtest"]["win_rate"])

    def test_no_signals_is_insufficient(self):
        snapshot = snapshot_with_signal_without_history()
        snapshot["data"].pop("signals")
        report = auditor.analyze(snapshot)
        self.assertEqual(report["audit_result"], "INSUFFICIENT_DATA")


if __name__ == "__main__":
    unittest.main()