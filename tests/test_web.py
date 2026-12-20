import csv
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from engine.web import create_server, render_index

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "samples" / "market_snapshot_sample.json"
OPENER = build_opener(ProxyHandler({}))


def write_prices(path: Path, days: int = 90):
    rows = []
    price = 3.0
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


class WebTests(unittest.TestCase):
    def test_index_contains_form(self):
        page = render_index({"price_provider": "sina", "capital": 1_000_000})
        self.assertIn("Instrument number", page)
        self.assertIn('action="/run"', page)

    def test_server_run_and_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prices = root / "510300.csv"
            write_prices(prices)
            config = {
                "db": str(root / "ftea.db"),
                "reports": str(root / "reports"),
                "ledger": str(root / "ledger"),
                "fred_snapshot": str(SAMPLE),
                "fred_config": None,
                "price_provider": "sina",
                "price_csv": None,
                "capital": 1_000_000.0,
                "with_trade": True,
            }
            server = create_server(config, "127.0.0.1", 0)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with OPENER.open(f"http://127.0.0.1:{port}/", timeout=10) as response:
                    self.assertIn("Instrument number", response.read().decode("utf-8"))

                body = urlencode({"ticker": "510300", "price_csv": str(prices)}).encode("utf-8")
                request = Request(
                    f"http://127.0.0.1:{port}/api/run",
                    data=body,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                with OPENER.open(request, timeout=30) as response:
                    summary = json.loads(response.read().decode("utf-8"))
                self.assertIn(summary["decision"], {"BUY", "HOLD", "WAIT", "SELL", "REJECT", "INSUFFICIENT_DATA", "STRONG_BUY", "STRONG_SELL"})
                self.assertIsNotNone(summary["run_id"])

                with OPENER.open(f"http://127.0.0.1:{port}/report/{summary['run_id']}", timeout=10) as response:
                    page = response.read().decode("utf-8")
                self.assertIn("<!doctype html>", page)
                self.assertIn(summary["decision"], page)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()