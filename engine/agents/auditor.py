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

MIN_TRADES = 20
MIN_SHARPE = 0.0
MIN_PROFIT_FACTOR = 1.0
MAX_DRAWDOWN = -0.25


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
                    "start_date": bars[0].get("date") if bars else None,
                    "end_date": bars[-1].get("date") if bars else None,
                    "bars": len(prices),
                    "cost_bps": params.get("cost_bps", 5),
                    "slippage": "not_modeled",
                    "benchmark": "not_supplied",
                    "in_sample": "not_separated",
                    "out_of_sample": "not_available",
                    "walk_forward": "not_available",
                    "market_regimes": "not_tested",
                    "cagr": stats["cagr"],
                    "sharpe": stats["sharpe"],
                    "sortino": stats["sortino"],
                    "max_drawdown": stats["max_drawdown"],
                    "profit_factor": stats["profit_factor"],
                    "win_rate": stats["win_rate"],
                    "trades": stats["trades"],
                }
            )

    has_high = any(discrepancy["severity"] == "high" for discrepancy in discrepancies)
    if has_high:
        signal_audit = FAIL
    elif checked == 0:
        signal_audit = INSUFFICIENT
    elif verified == checked:
        signal_audit = PASS
    else:
        signal_audit = INSUFFICIENT
    timestamp_validation = FAIL if lookahead_flag else PASS

    trades = backtest.get("trades")
    sharpe = backtest.get("sharpe")
    profit_factor = backtest.get("profit_factor")
    drawdown = backtest.get("max_drawdown")
    if primary_strategy is None or trades is None:
        performance_audit = INSUFFICIENT
    elif (sharpe is not None and sharpe <= MIN_SHARPE) or (
        profit_factor is not None and profit_factor < MIN_PROFIT_FACTOR
    ) or (drawdown is not None and drawdown <= MAX_DRAWDOWN):
        performance_audit = FAIL
    elif trades < MIN_TRADES:
        performance_audit = INSUFFICIENT
    else:
        performance_audit = PASS
    robustness = INSUFFICIENT
    statistical_confidence = (
        "LOW"
        if performance_audit != PASS or robustness == INSUFFICIENT or trades is None or trades < MIN_TRADES
        else "MEDIUM"
    )

    failure_reasons: list[str] = []
    if signal_audit == FAIL:
        failure_reasons.append("SIGNAL_REPRODUCIBILITY_FAIL")
    if timestamp_validation == FAIL:
        failure_reasons.append("LOOKAHEAD_BIAS_DETECTED")
    if performance_audit == FAIL:
        failure_reasons.append("PERFORMANCE_FAIL")
    if signal_audit == FAIL or timestamp_validation == FAIL or performance_audit == FAIL:
        audit_result = FAIL
        strategy_approval = "REJECT" if (signal_audit == FAIL or timestamp_validation == FAIL) else "RESEARCH_ONLY"
        severity = "critical" if lookahead_flag else "high"
    elif signal_audit == INSUFFICIENT or performance_audit == INSUFFICIENT or robustness == INSUFFICIENT:
        audit_result = CONDITIONAL
        strategy_approval = "RESEARCH_ONLY"
        severity = "medium"
    else:
        audit_result = PASS
        strategy_approval = "APPROVED"
        severity = "low"

    bias_checks = {
        "lookahead_bias": "detected" if lookahead_flag else "not_detected",
        "survivorship_bias": "requires_review",
        "overfitting": "requires_review",
    }

    report.findings.append(
        f"Signal reproducibility: {signal_audit}; timestamp validation: {timestamp_validation}; "
        f"performance: {performance_audit}; robustness: {robustness}; overall: {audit_result} ({strategy_approval})."
    )
    if discrepancies:
        report.findings.append(f"{len(discrepancies)} discrepancy(ies) found.")
    if lookahead_flag:
        report.risks.append("Look-ahead risk detected in price history.")
    if primary_strategy:
        report.findings.append(
            f"Backtest of {primary_strategy}: CAGR {backtest['cagr']}, Sharpe {sharpe}, "
            f"max drawdown {drawdown}, trades {trades}."
        )
    if trades is not None and trades < MIN_TRADES:
        report.risks.append(f"Only {trades} historical trades (<{MIN_TRADES}); statistical evidence is insufficient.")
    if performance_audit == FAIL:
        report.risks.append("Backtest profitability/risk-adjusted performance failed the approval thresholds.")
    if backtest["win_rate"] is not None:
        report.risks.append("A high win rate alone does not imply a profitable or robust strategy.")

    add_evidence(
        report,
        "Signals recalculated independently",
        calculation=f"checked={checked}, verified={verified}, discrepancies={len(discrepancies)}",
    )

    report.confidence = round(0.4 + 0.3 * (verified / checked if checked else 0.0) + 0.2 * (1 if performance_audit == PASS else 0.0), 2)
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
            "signal_audit": signal_audit,
            "signal_reproducibility": signal_audit,
            "timestamp_validation": timestamp_validation,
            "failure_reasons": failure_reasons,
            "performance_audit": performance_audit,
            "performance_status": performance_audit,
            "robustness": robustness,
            "robustness_status": robustness,
            "statistical_confidence": statistical_confidence,
            "overall_status": audit_result,
            "strategy_approval": strategy_approval,
            "thresholds": {
                "min_trades": MIN_TRADES,
                "min_sharpe": MIN_SHARPE,
                "min_profit_factor": MIN_PROFIT_FACTOR,
                "max_drawdown": MAX_DRAWDOWN,
            },
            "audit_result": audit_result,
            "severity": severity,
            "recommendations": recommendations,
        }
    )
    return report.to_dict()