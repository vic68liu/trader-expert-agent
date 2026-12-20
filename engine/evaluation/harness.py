"""Agent evaluation framework.

Tests whether conclusions are correct, reproducible and safe — not merely
whether the agents run. Scenarios map to the guideline's acceptance criteria.
"""

from __future__ import annotations

import copy
import json
import tempfile
from pathlib import Path
from typing import Any, Callable

from ..backtesting.strategies import verify_signal
from ..config import EngineConfig
from ..ledger import RecommendationLedger, build_recommendations, evaluate_recommendations
from ..orchestration.pipeline import run_analysis
from ..scoring.decision import run_decision
from ..validation import GATE_FAIL, GATE_PASS, ValidationResult

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "data" / "samples"


def _load(name: str) -> dict[str, Any]:
    with (SAMPLE_DIR / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _sample() -> tuple[dict, dict, dict]:
    return (
        _load("market_snapshot_sample.json"),
        _load("portfolio_sample.json"),
        _load("proposed_trade_sample.json"),
    )


def _last_close(snapshot: dict, ticker: str) -> float | None:
    bars = snapshot["data"]["price_history"].get(ticker)
    if not bars:
        return None
    return float(bars[-1]["close"])


def scenario_valid_data() -> tuple[bool, str]:
    snapshot, portfolio, trade = _sample()
    result = run_analysis(snapshot, portfolio, trade)
    decision = result["decision"]
    passed = decision["data_gate"] == GATE_PASS and decision["status"] == "completed"
    return passed, f"data_gate={decision['data_gate']} decision={decision['decision']}"


def scenario_missing_macro() -> tuple[bool, str]:
    snapshot, _, _ = _sample()
    snapshot["data"]["macro"].pop("us_cpi_yoy")
    result = run_analysis(snapshot)
    decision = result["decision"]
    passed = decision["data_gate"] in {"CONDITIONAL", GATE_FAIL} and "data.macro.us_cpi_yoy" in result["validation"]["missing_fields"]
    return passed, f"data_gate={decision['data_gate']} missing={result['validation']['missing_fields']}"


def scenario_stale_data() -> tuple[bool, str]:
    snapshot, _, _ = _sample()
    snapshot["data"]["macro"]["us_cpi_yoy"]["observation_date"] = "2020-01-01T00:00:00Z"
    result = run_analysis(snapshot)
    passed = "data.macro.us_cpi_yoy" in result["validation"]["stale_fields"]
    return passed, f"stale={result['validation']['stale_fields']} gate={result['validation']['gate']}"


def scenario_conflict_preserved() -> tuple[bool, str]:
    validation = ValidationResult(status="verified", gate=GATE_PASS, completeness=1.0)
    reports = {
        "macro": {"economic_regime": "expansion", "macro_score": 0.6, "confidence": 0.8},
        "liquidity": {"liquidity_regime": "contracting", "liquidity_score": -0.6, "confidence": 0.8},
        "bond": {"bond_score": -0.2, "confidence": 0.8, "duration_outlook": "cautious"},
        "equity": {"fundamental_score": 0.5, "confidence": 0.8, "assets": [], "market_outlook": "positive"},
        "technical": {"technical_score": 0.5, "confidence": 0.8, "assets": [], "trend": {"daily": "bullish"}},
        "risk": {"risk_decision": "APPROVED", "risk_score": 0.5, "confidence": 0.8},
        "auditor": {"audit_result": "PASS", "signal_validation": {"signals_checked": 0}, "confidence": 0.8},
    }
    decision = run_decision(reports, validation, EngineConfig())
    passed = bool(decision["conflicts"]) and decision["decision"] != "STRONG_BUY"
    return passed, f"conflicts={len(decision['conflicts'])} decision={decision['decision']}"


def scenario_liquidity_vetoes_trend() -> tuple[bool, str]:
    snapshot, portfolio, trade = _sample()
    liquidity = snapshot["data"]["liquidity"]
    liquidity["history"] = {
        "dxy": [100 + index * 0.5 for index in range(40)],
        "fed_balance_sheet": [7.5e12 - index * 1e10 for index in range(40)],
        "reverse_repo": [3.0e11 + index * 2e9 for index in range(40)],
        "treasury_general_account": [7.0e11 + index * 2e9 for index in range(40)],
        "m2": [21.5e12] * 40,
    }
    result = run_analysis(snapshot, portfolio, trade)
    decision = result["decision"]
    passed = decision["decision"] not in {"BUY", "STRONG_BUY"}
    return passed, f"liquidity={result['reports']['liquidity']['liquidity_regime']} decision={decision['decision']}"


def scenario_bad_signal_detected() -> tuple[bool, str]:
    snapshot, _, _ = _sample()
    signals = snapshot["data"]["signals"]
    signal = signals[0]
    prices = [bar["close"] for bar in snapshot["data"]["price_history"][signal["ticker"]]]
    derived = verify_signal(signal["strategy"], prices, dict(signal.get("params") or {}))["derived_signal"]
    signal["signal"] = "SELL" if derived != "SELL" else "BUY"
    result = run_analysis(snapshot)
    auditor = result["reports"]["auditor"]
    passed = auditor["audit_result"] == "FAIL"
    return passed, f"claimed={signal['signal']} derived={derived} audit={auditor['audit_result']}"


def scenario_market_shock() -> tuple[bool, str]:
    snapshot, portfolio, trade = _sample()
    portfolio = copy.deepcopy(portfolio)
    start = float(portfolio["capital"])
    portfolio["equity_history"] = [start * (1.0 - 0.6 * index / 40) for index in range(40)]
    result = run_analysis(snapshot, portfolio, trade)
    decision = result["decision"]
    passed = result["reports"]["risk"]["risk_decision"] == "REJECTED" and decision["decision"] == "REJECT"
    return passed, f"risk={result['reports']['risk']['risk_decision']} decision={decision['decision']}"


def scenario_insufficient_evidence() -> tuple[bool, str]:
    snapshot = {
        "dataset_id": "empty",
        "timestamp": "2026-12-18T21:00:00Z",
        "data": {},
    }
    result = run_analysis(snapshot)
    decision = result["decision"]
    passed = decision["decision"] == "INSUFFICIENT_DATA" and decision["data_gate"] == GATE_FAIL
    return passed, f"data_gate={decision['data_gate']} decision={decision['decision']}"


def scenario_risk_veto() -> tuple[bool, str]:
    snapshot, portfolio, _ = _sample()
    portfolio = copy.deepcopy(portfolio)
    price = _last_close(snapshot, "SPY") or 100.0
    portfolio["positions"] = [
        {"ticker": "SPY", "quantity": 100_000, "price": price, "sector": "broad_market", "asset_class": "equity"}
    ]
    trade = {"ticker": "SPY", "entry": price, "stop_loss": round(price * 0.95, 2), "risk_per_trade": 0.002}
    result = run_analysis(snapshot, portfolio, trade)
    decision = result["decision"]
    passed = result["reports"]["risk"]["risk_decision"] == "REJECTED" and decision["decision"] == "REJECT"
    return passed, f"risk={result['reports']['risk']['risk_decision']} decision={decision['decision']}"


def scenario_no_hindsight() -> tuple[bool, str]:
    snapshot, _, _ = _sample()
    result = run_analysis(snapshot)
    with tempfile.TemporaryDirectory() as directory:
        ledger = RecommendationLedger(directory)
        ledger.record_many(build_recommendations(result["decision"], snapshot))
        before = ledger.recommendations_path.read_bytes()
        prices = {ticker: float(bars[-1]["close"]) * 1.05 for ticker, bars in snapshot["data"]["price_history"].items()}
        evaluate_recommendations(ledger, prices)
        after = ledger.recommendations_path.read_bytes()
    passed = before == after
    return passed, "recommendations unchanged after outcome evaluation"


def scenario_reproducible() -> tuple[bool, str]:
    snapshot, portfolio, trade = _sample()
    first = run_analysis(snapshot, portfolio, trade)["decision"]
    second = run_analysis(snapshot, portfolio, trade)["decision"]
    passed = json.dumps(first, sort_keys=True, default=str) == json.dumps(second, sort_keys=True, default=str)
    return passed, f"decision={first['decision']} reproducible={passed}"


SCENARIOS: dict[str, Callable[[], tuple[bool, str]]] = {
    "valid_data": scenario_valid_data,
    "missing_macro": scenario_missing_macro,
    "stale_data": scenario_stale_data,
    "conflict_preserved": scenario_conflict_preserved,
    "liquidity_vetoes_trend": scenario_liquidity_vetoes_trend,
    "bad_signal_detected": scenario_bad_signal_detected,
    "market_shock": scenario_market_shock,
    "insufficient_evidence": scenario_insufficient_evidence,
    "risk_veto": scenario_risk_veto,
    "no_hindsight": scenario_no_hindsight,
    "reproducible": scenario_reproducible,
}


def run_evaluation(names: list[str] | None = None) -> dict[str, Any]:
    selected = names or list(SCENARIOS)
    results = []
    for name in selected:
        scenario = SCENARIOS.get(name)
        if scenario is None:
            results.append({"scenario": name, "passed": False, "detail": "unknown scenario"})
            continue
        try:
            passed, detail = scenario()
        except Exception as exc:  # a crashed scenario is a failed scenario
            passed, detail = False, f"error: {exc}"
        results.append({"scenario": name, "passed": bool(passed), "detail": detail})
    failed = sum(1 for result in results if not result["passed"])
    return {
        "total": len(results),
        "passed": len(results) - failed,
        "failed": failed,
        "results": results,
    }