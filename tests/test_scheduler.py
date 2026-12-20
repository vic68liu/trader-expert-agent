import json
import tempfile
import unittest
from pathlib import Path

from engine.orchestration.scheduler import run_cycle, run_loop

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def load(name):
    with (SAMPLE_DIR / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


class SchedulerTests(unittest.TestCase):
    def test_run_cycle_writes_report_and_ledger(self):
        snapshot = load("market_snapshot_sample.json")
        portfolio = load("portfolio_sample.json")
        trade = load("proposed_trade_sample.json")
        prices = {
            ticker: bars[-1]["close"] * 1.03 for ticker, bars in snapshot["data"]["price_history"].items()
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            summary = run_cycle(
                snapshot,
                portfolio,
                trade,
                ledger_dir=root / "ledger",
                report_dir=root / "reports",
                evaluate_prices=prices,
            )
            self.assertIn(summary["decision"], {"BUY", "HOLD", "WAIT", "STRONG_BUY"})
            self.assertTrue(Path(summary["report_path"]).exists())
            self.assertGreaterEqual(len(summary["recommendations"]), 1)
            self.assertTrue((root / "ledger" / "recommendations.jsonl").exists())
            self.assertTrue((root / "ledger" / "outcomes.jsonl").exists())

    def test_run_loop_iterations_and_sleep(self):
        calls = []
        sleeps = []

        def cycle():
            calls.append(1)
            return {"decision": "HOLD"}

        results = run_loop(cycle, interval_seconds=5, iterations=3, sleep=lambda seconds: sleeps.append(seconds))
        self.assertEqual(len(results), 3)
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [5, 5])

if __name__ == "__main__":
    unittest.main()