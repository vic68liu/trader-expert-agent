import json
import tempfile
import unittest
from pathlib import Path

from engine.ledger import RecommendationLedger, build_recommendations
from engine.orchestration.pipeline import run_analysis
from engine.store import (
    connect,
    daily_summary,
    get_report,
    get_run,
    list_runs,
    save_ledger,
    save_run,
)

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def load(name):
    with (SAMPLE_DIR / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


class StoreTests(unittest.TestCase):
    def test_save_run_and_query(self):
        snapshot = load("market_snapshot_sample.json")
        result = run_analysis(snapshot, load("portfolio_sample.json"), load("proposed_trade_sample.json"))
        with tempfile.TemporaryDirectory() as directory:
            connection = connect(Path(directory) / "ftea.db")
            run_id = save_run(connection, result, snapshot)
            self.assertTrue(run_id.startswith("RUN-"))

            runs = list_runs(connection)
            self.assertEqual(len(runs), 1)
            self.assertEqual(runs[0]["decision"], result["decision"]["decision"])

            record = get_run(connection, run_id)
            self.assertIsNotNone(record)
            self.assertEqual(record["result"]["decision"]["decision"], result["decision"]["decision"])
            self.assertEqual(len(record["reports"]), 7)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 1)
            connection.close()

    def test_save_is_idempotent_per_run(self):
        snapshot = load("market_snapshot_sample.json")
        result = run_analysis(snapshot)
        with tempfile.TemporaryDirectory() as directory:
            connection = connect(Path(directory) / "ftea.db")
            run_id = save_run(connection, result, snapshot)
            save_run(connection, result, snapshot, run_id=run_id)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM agent_reports").fetchone()[0], 7)
            connection.close()

    def test_save_report_by_date(self):
        snapshot = load("market_snapshot_sample.json")
        result = run_analysis(snapshot)
        html = "<!doctype html><html><body>report</body></html>"
        with tempfile.TemporaryDirectory() as directory:
            connection = connect(Path(directory) / "ftea.db")
            run_id = save_run(connection, result, snapshot, html=html, title="Test report")
            report = get_report(connection, run_id)
            self.assertIsNotNone(report)
            self.assertEqual(report["html"], html)
            self.assertEqual(report["run_date"], "2026-12-18")

            runs = list_runs(connection)
            self.assertEqual(runs[0]["run_date"], "2026-12-18")
            self.assertEqual(runs[0]["has_report"], 1)
            self.assertEqual(len(list_runs(connection, date="2026-12-18")), 1)
            self.assertEqual(len(list_runs(connection, date="2000-01-01")), 0)

            daily = daily_summary(connection)
            self.assertEqual(daily[0]["run_date"], "2026-12-18")
            self.assertEqual(daily[0]["runs"], 1)
            connection.close()

    def test_save_ledger(self):
        snapshot = load("market_snapshot_sample.json")
        result = run_analysis(snapshot)
        with tempfile.TemporaryDirectory() as directory:
            ledger_dir = Path(directory) / "ledger"
            ledger = RecommendationLedger(ledger_dir)
            ledger.record_many(build_recommendations(result["decision"], snapshot))
            connection = connect(Path(directory) / "ftea.db")
            counts = save_ledger(connection, ledger_dir)
            self.assertGreaterEqual(counts["recommendations"], 1)
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM ledger_recommendations").fetchone()[0],
                counts["recommendations"],
            )
            connection.close()


if __name__ == "__main__":
    unittest.main()