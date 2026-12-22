import json
import tempfile
import unittest
from pathlib import Path

from engine.providers.profile import fetch_etf_profile, update_master

JS = 'fS_name = "测试ETF"; Data_fluctuationScale = {"categories":["2026-09-30"],"series":[{"y":12.5,"mom":"1%"}]};'
F10 = "<th>管理费率</th><td>0.50%（每年）</td><th>跟踪标的</th><td>测试指数</td>"


def fake_text(url, params):
    return JS if "pingzhongdata" in url else F10


class ProfileTests(unittest.TestCase):
    def test_fetch_profile_parses_values(self):
        profile = fetch_etf_profile("510300", fake_text)
        self.assertEqual(profile["official_name"], "测试ETF")
        self.assertEqual(profile["underlying_index"], "测试指数")
        self.assertAlmostEqual(profile["aum"], 1.25e9)
        self.assertAlmostEqual(profile["expense_ratio"], 0.005)
        self.assertEqual(profile["instrument_type"], "etf")

    def test_update_master_merges(self):
        with tempfile.TemporaryDirectory() as directory:
            master = Path(directory) / "instruments.json"
            master.write_text(json.dumps({"510300": {"official_name": "old", "exchange": "SSE"}}), encoding="utf-8")
            update_master("510300", fetch_etf_profile("510300", fake_text), master)
            data = json.loads(master.read_text(encoding="utf-8"))
            self.assertEqual(data["510300"]["official_name"], "测试ETF")
            self.assertEqual(data["510300"]["exchange"], "SSE")
            self.assertAlmostEqual(data["510300"]["expense_ratio"], 0.005)


if __name__ == "__main__":
    unittest.main()