"""Historical ledger backfill.

Snapshots are processed chronologically. At each snapshot we first mark existing
open recommendations to that snapshot's prices, then record the new
recommendations. A recommendation is therefore never evaluated with data from the
same moment it was created, which avoids hindsight bias.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from ..agents._helpers import closes, equity_entries
from ..config import EngineConfig
from ..contracts import parse_datetime
from ..orchestration.pipeline import run_analysis
from .evaluation import build_recommendations, evaluate_recommendations
from .ledger import RecommendationLedger


def prices_from_snapshot(snapshot: Mapping[str, Any]) -> dict[str, float]:
    prices: dict[str, float] = {}
    for entry in equity_entries(snapshot):
        ticker = entry.get("ticker")
        if not isinstance(ticker, str):
            continue
        price = entry.get("price")
        if isinstance(price, Mapping):
            price = price.get("value")
        if isinstance(price, (int, float)) and not isinstance(price, bool):
            prices[ticker] = float(price)
            continue
        series = closes(snapshot, ticker)
        if series:
            prices[ticker] = series[-1]
    return prices


def _order_key(snapshot: Mapping[str, Any]) -> datetime:
    parsed = parse_datetime(snapshot.get("timestamp"))
    return parsed or datetime.min.replace(tzinfo=timezone.utc)


def backfill(
    ledger: RecommendationLedger,
    snapshots: Sequence[Mapping[str, Any]],
    portfolio: Mapping[str, Any] | None = None,
    trade: Mapping[str, Any] | None = None,
    config: EngineConfig | None = None,
) -> dict[str, Any]:
    ordered = sorted(snapshots, key=_order_key)
    recorded = 0
    evaluated = 0
    skipped = 0
    cycles: list[dict[str, Any]] = []

    for snapshot in ordered:
        prices = prices_from_snapshot(snapshot)
        outcomes = evaluate_recommendations(ledger, prices, timestamp=snapshot.get("timestamp"))
        result = run_analysis(snapshot, portfolio, trade, config)
        ids = ledger.record_many(build_recommendations(result["decision"], snapshot))
        recorded += len(ids)
        evaluated += len(outcomes)
        if result["decision"]["decision"] == "INSUFFICIENT_DATA":
            skipped += 1
        cycles.append(
            {
                "timestamp": snapshot.get("timestamp"),
                "decision": result["decision"]["decision"],
                "recorded": len(ids),
                "evaluated": len(outcomes),
            }
        )

    return {
        "snapshots": len(ordered),
        "recorded": recorded,
        "evaluated": evaluated,
        "insufficient_data_cycles": skipped,
        "cycles": cycles,
        "performance": None,
    }