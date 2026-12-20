"""Build ledger records from decisions and evaluate their outcomes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

from ..backtesting.metrics import performance
from ..contracts import parse_datetime, to_iso
from ..agents._helpers import benchmark_ticker, closes
from .ledger import RecommendationLedger

ACTIONABLE = {"BUY", "STRONG_BUY", "SELL", "STRONG_SELL"}


def _last_close(snapshot: Mapping[str, Any], ticker: str) -> float | None:
    prices = closes(snapshot, ticker)
    return prices[-1] if prices else None


def build_recommendations(
    decision: Mapping[str, Any],
    snapshot: Mapping[str, Any],
    benchmark: str | None = None,
) -> list[dict[str, Any]]:
    timestamp = to_iso(snapshot.get("timestamp")) or decision.get("as_of")
    dataset_id = snapshot.get("dataset_id")
    benchmark_symbol = benchmark or benchmark_ticker(snapshot)
    benchmark_entry = _last_close(snapshot, benchmark_symbol)
    direction_default = decision.get("decision")

    recommendations: list[dict[str, Any]] = []
    for opportunity in decision.get("opportunities", []) or []:
        ticker = opportunity.get("ticker") or opportunity.get("asset")
        direction = opportunity.get("direction") or direction_default
        entry = opportunity.get("reference_price")
        if entry is None and isinstance(ticker, str):
            entry = _last_close(snapshot, ticker)
        actionable = direction in ACTIONABLE and entry is not None
        recommendations.append(
            {
                "timestamp": timestamp,
                "dataset_id": dataset_id,
                "market_regime": decision.get("market_regime"),
                "decision": direction_default,
                "asset": opportunity.get("asset") or ticker,
                "ticker": ticker,
                "direction": direction,
                "horizon": opportunity.get("horizon"),
                "entry_reference_price": entry,
                "target": opportunity.get("target"),
                "stop_loss": opportunity.get("stop_loss"),
                "invalidation": opportunity.get("invalidation", []),
                "confidence": decision.get("confidence"),
                "reasoning": decision.get("reasoning_summary", []),
                "benchmark": benchmark_symbol,
                "benchmark_entry_price": benchmark_entry,
                "actionable": bool(actionable),
                "status": "open" if actionable else "informational",
            }
        )

    if not recommendations:
        actionable = direction_default in ACTIONABLE and benchmark_entry is not None
        recommendations.append(
            {
                "timestamp": timestamp,
                "dataset_id": dataset_id,
                "market_regime": decision.get("market_regime"),
                "decision": direction_default,
                "asset": benchmark_symbol,
                "ticker": benchmark_symbol,
                "direction": direction_default,
                "horizon": None,
                "entry_reference_price": benchmark_entry if actionable else None,
                "target": None,
                "stop_loss": None,
                "invalidation": [],
                "confidence": decision.get("confidence"),
                "reasoning": decision.get("reasoning_summary", []),
                "benchmark": benchmark_symbol,
                "benchmark_entry_price": benchmark_entry,
                "actionable": actionable,
                "status": "open" if actionable else "informational",
            }
        )
    return recommendations


def _direction_return(direction: str | None, entry: float, exit_price: float) -> float | None:
    if entry == 0:
        return None
    if direction in ("BUY", "STRONG_BUY"):
        return exit_price / entry - 1.0
    if direction in ("SELL", "STRONG_SELL"):
        return 1.0 - exit_price / entry
    return None


def evaluate_recommendations(
    ledger: RecommendationLedger,
    prices: Mapping[str, float],
    benchmark_price: float | None = None,
    timestamp: Any | None = None,
) -> list[dict[str, Any]]:
    evaluated_at = to_iso(timestamp) or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    closed = ledger.closed_ids()
    new_outcomes: list[dict[str, Any]] = []

    for recommendation in ledger.recommendations():
        rec_id = recommendation.get("rec_id")
        if not rec_id or rec_id in closed or not recommendation.get("actionable"):
            continue
        entry = recommendation.get("entry_reference_price")
        ticker = recommendation.get("ticker")
        if entry is None or not isinstance(ticker, str) or ticker not in prices:
            continue
        exit_price = float(prices[ticker])
        trade_return = _direction_return(recommendation.get("direction"), float(entry), exit_price)
        if trade_return is None:
            continue

        benchmark = recommendation.get("benchmark")
        benchmark_exit = benchmark_price
        if benchmark_exit is None and isinstance(benchmark, str):
            benchmark_exit = prices.get(benchmark)
        benchmark_entry = recommendation.get("benchmark_entry_price")
        benchmark_return = None
        if benchmark_exit is not None and benchmark_entry not in (None, 0):
            benchmark_return = float(benchmark_exit) / float(benchmark_entry) - 1.0

        entered = parse_datetime(recommendation.get("timestamp"))
        exited = parse_datetime(evaluated_at)
        holding_days = None
        if entered is not None and exited is not None:
            holding_days = round((exited - entered).total_seconds() / 86400.0, 2)

        outcome = {
            "rec_id": rec_id,
            "evaluated_at": evaluated_at,
            "exit_price": exit_price,
            "benchmark_exit_price": benchmark_exit,
            "return_pct": round(trade_return * 100.0, 4),
            "benchmark_return_pct": None if benchmark_return is None else round(benchmark_return * 100.0, 4),
            "alpha_pct": None if benchmark_return is None else round((trade_return - benchmark_return) * 100.0, 4),
            "holding_days": holding_days,
        }
        ledger.record_outcome(outcome)
        new_outcomes.append(outcome)
    return new_outcomes


def performance_summary(ledger: RecommendationLedger) -> dict[str, Any]:
    recommendations = ledger.recommendations()
    outcomes = ledger.outcomes()
    actionable = [item for item in recommendations if item.get("actionable")]
    open_count = max(0, len(actionable) - len(outcomes))

    returns_pct = [float(outcome["return_pct"]) for outcome in outcomes if outcome.get("return_pct") is not None]
    returns = [value / 100.0 for value in returns_pct]
    equity = [1.0]
    for value in returns:
        equity.append(equity[-1] * (1.0 + value))
    stats = performance(equity, trades=returns, periods_per_year=252)
    alphas = [float(outcome["alpha_pct"]) for outcome in outcomes if outcome.get("alpha_pct") is not None]

    return {
        "recommendations_total": len(recommendations),
        "actionable": len(actionable),
        "open_trades": open_count,
        "closed_trades": len(outcomes),
        "win_rate": stats["win_rate"],
        "profit_factor": stats["profit_factor"],
        "average_return_pct": None if stats["average_return"] is None else round(stats["average_return"] * 100.0, 4),
        "total_return_pct": None if stats["total_return"] is None else round(stats["total_return"] * 100.0, 4),
        "max_drawdown": stats["max_drawdown"],
        "sharpe": stats["sharpe"],
        "sortino": stats["sortino"],
        "hit_rate": stats["win_rate"],
        "benchmark_relative_return_pct": None if not alphas else round(sum(alphas) / len(alphas), 4),
        "limitations": [
            "Trade-level Sharpe/Sortino are approximate and not annualized by calendar time.",
            "Outcomes depend on the prices supplied at evaluation time.",
        ],
    }