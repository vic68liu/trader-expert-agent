"""Trading System Auditor: independent signal and backtest verification."""

from __future__ import annotations

from typing import Any, Mapping

from ..backtesting.metrics import performance
from ..backtesting.strategies import STRATEGIES, run_strategy, verify_signal
from ..contracts import add_evidence, new_report, parse_datetime
from ._helpers import closes, price_history, signals

PASS = "PASS"
CONDITIONAL = "CONDITIONAL_PASS"
FAIL = "FAIL"
INSUFFICIENT = "INSUFFICIENT_DATA"


def _lookahead_risk(bars: list[Mapping[str, Any]], snapshot: Mapping[str, Any]) -> tuple[bool, str | None]:
    dates = [parse_datetime(bar.get("date")) for bar in bars]
    valid = [date for date in dates if date is not None]
    if len(valid) != len(dates):
        return True, "price history contains missing or invalid dates"
    if valid != sorted(valid):
        return True, "price history is not chronologically sorted"
    snapshot_time = parse_datetime(snapshot.get("timestamp"))
    if snapshot_time is not None and valid and valid[-1] > snapshot_time:
        return True, "price history contains bars after the snapshot timestamp"
    return False, None


def analyze(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    report = new_report("trading_system_auditor", snapshot)
    items = signals(snapshot)

    if not items:
        report.status = "insufficient_data"
        report.confidence = 0.0
        report.limitations.append("no trading signals supplied to audit")
        report.extra.update(
            {
                "strategy_name": None,
                "signal_validation": {"signals_checked": 0, "signals_verified": 0, "discrepancies": []},
                "backtest": {"cagr": None, "sharpe": None, "sortino": None, "max_drawdown": None, "profit_factor": None},
                "bias_checks": {"lookahead_bias": "unknown", "survivorship_bias": "unknown", "overfitting": "unknown"},
                "audit_result": INSUFFICIENT,
                "severity": "unknown",
                "recommendations": ["Provide signals with strategy definitions to enable an audit."],
            }
        )
        return report.to_dict()

    discrepancies: list[dict[str, Any]] = []
    verified = 0
    lookahead_flag = False
    lookahead_reasons: list[str] = []
    backtest: dict[str, Any] = {
        "cagr": None,
        "sharpe": None,
        "sortino": None,
        "max_drawdown": None,
        "profit_factor": None,
        "win_rate": None,
        "trades": None,
    }
    primary_strategy: str | None = None
    checked = 0

    for item in items:
        ticker = str(item.get("ticker") or "")
        strategy = item.get("strategy")
        params = item.get("params") if isinstance(item.get("params"), Mapping) else {}
        claimed = item.get("signal")
        bars = price_history(snapshot, ticker)
        prices = closes(snapshot, ticker)
        checked += 1
        if not ticker or not prices:
            discrepancies.append({"ticker": ticker, "issue": "no price history", "severity": "high"})
            continue
        has_lookahead, reason = _lookahead_risk(bars, snapshot)
        if has_lookahead:
            lookahead_flag = True
            if reason:
                lookahead_reasons.append(f"{ticker}: {reason}")

        if strategy not in STRATEGIES:
            discrepancies.append(
                {"ticker": ticker, "issue": f"strategy '{strategy}' cannot be independently reproduced", "severity": "medium"}
            )
            continue

        verification = verify_signal(str(strategy), prices, dict(params), str(claimed) if claimed else None)
        if verification["reproducible"]:
            verified += 1
        else:
            discrepancies.append(
                {
                    "ticker": ticker,
                    "issue": f"claimed {claimed} but recomputation gives {verification['derived_signal']}",
                    "severity": "high",
                }
            )

        if primary_strategy is None:
            primary_strategy = str(strategy)
            result = run_strategy(str(strategy), prices, dict(params))
            stats = performance(
                result["equity_curve"],
                trades=result["trades"],
                positions=result["positions"],
            )
            backtest.update(
                {
                    "cagr": stats["cagr"],
                    "sharpe": stats["sharpe"],
                    "sortino": stats["sortino"],
                    "max_drawdown": stats["max_drawdown"],
                    "profit_factor": stats["profit_factor"],
                    "win_rate": stats["win_rate"],
                    "trades": stats["trades"],
                }
            )

    if lookahead_flag:
        audit_result = FAIL
        severity = "critical"
    elif any(discrepancy["severity"] == "high" for discrepancy in discrepancies):
        audit_result = FAIL
        severity = "high"
    elif discrepancies:
        audit_result = CONDITIONAL
        severity = "medium"
    else:
        audit_result = PASS if verified == checked and not lookahead_flag else CONDITIONAL
        severity = "low"

    bias_checks = {
        "lookahead_bias": "detected" if lookahead_flag else "not_detected",
        "survivorship_bias": "requires_review",
        "overfitting": "requires_review",
    }

    report.findings.append(
        f"Audited {checked} signal(s); {verified} reproducible; result {audit_result}."
    )
    if discrepancies:
        report.findings.append(f"{len(discrepancies)} discrepancy(ies) found.")
    if lookahead_flag:
        report.risks.append("Look-ahead risk detected in price history.")
    if primary_strategy:
        report.findings.append(
            f"Backtest of {primary_strategy}: CAGR {backtest['cagr']}, Sharpe {backtest['sharpe']}, max drawdown {backtest['max_drawdown']}."
        )
    if backtest["win_rate"] is not None:
        report.risks.append("A high win rate alone does not imply a profitable or robust strategy.")

    add_evidence(
        report,
        "Signals recalculated independently",
        calculation=f"checked={checked}, verified={verified}, discrepancies={len(discrepancies)}",
    )

    report.confidence = round(0.5 + 0.4 * (verified / checked if checked else 0.0), 2)
    report.data_quality = "verified" if not discrepancies else "partial"
    report.watch_indicators.extend(["signal_reproducibility", "out_of_sample_performance", "transaction_costs"])

    recommendations: list[str] = []
    if discrepancies:
        recommendations.append("Resolve signal discrepancies before trusting the strategy.")
    if lookahead_flag:
        recommendations.append("Remove future data and enforce strict timestamp alignment.")
    recommendations.append("Validate on out-of-sample and walk-forward data.")
    recommendations.append("Include realistic transaction costs and slippage.")

    report.extra.update(
        {
            "strategy_name": primary_strategy,
            "signal_validation": {
                "signals_checked": checked,
                "signals_verified": verified,
                "discrepancies": discrepancies,
            },
            "backtest": backtest,
            "bias_checks": bias_checks,
            "audit_result": audit_result,
            "severity": severity,
            "recommendations": recommendations,
        }
    )
    return report.to_dict()