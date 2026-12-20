"""Scheduled analysis cycles with report writing and ledger recording."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from ..config import EngineConfig
from ..ledger import RecommendationLedger, build_recommendations, evaluate_recommendations
from ..reporting.full import build_full_report
from ..store import connect as db_connect
from ..store import save_ledger as db_save_ledger
from ..store import save_run as db_save_run
from .pipeline import run_analysis


def run_cycle(
    snapshot: Mapping[str, Any],
    portfolio: Mapping[str, Any] | None = None,
    trade: Mapping[str, Any] | None = None,
    config: EngineConfig | None = None,
    ledger_dir: str | Path = "data/ledger",
    report_dir: str | Path = "reports/scheduled",
    evaluate_prices: Mapping[str, float] | None = None,
    timestamp: Any | None = None,
    html_dir: str | Path | None = None,
    db_path: str | Path | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    result = run_analysis(snapshot, portfolio, trade, config)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    report_path = Path(report_dir) / f"analysis-{stamp}.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(result["markdown"], encoding="utf-8")

    ledger = RecommendationLedger(ledger_dir)
    rec_ids = ledger.record_many(build_recommendations(result["decision"], snapshot))
    evaluated = evaluate_recommendations(ledger, evaluate_prices, timestamp=timestamp) if evaluate_prices else []

    html = None
    html_path = None
    if html_dir is not None or db_path is not None:
        html = build_full_report(result, snapshot, ledger.merged(), title or f"FTEA {snapshot.get('dataset_id', 'report')}")
    if html_dir is not None and html is not None:
        html_path = Path(html_dir) / f"analysis-{stamp}.html"
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(html, encoding="utf-8")

    run_id = None
    if db_path is not None:
        connection = db_connect(db_path)
        try:
            run_id = db_save_run(connection, result, snapshot, html=html, title=title)
            db_save_ledger(connection, ledger_dir)
        finally:
            connection.close()

    return {
        "decision": result["decision"]["decision"],
        "market_regime": result["decision"]["market_regime"],
        "data_gate": result["decision"]["data_gate"],
        "risk_gate": result["decision"]["risk_gate"],
        "report_path": str(report_path),
        "html_path": None if html_path is None else str(html_path),
        "run_id": run_id,
        "recommendations": rec_ids,
        "evaluated": evaluated,
        "result": result,
    }


def run_loop(
    cycle: Callable[[], dict[str, Any]],
    interval_seconds: float = 3600.0,
    iterations: int | None = 1,
    sleep: Callable[[float], None] = time.sleep,
    on_cycle: Callable[[dict[str, Any]], None] | None = None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    index = 0
    while True:
        summary = cycle()
        results.append(summary)
        if on_cycle is not None:
            on_cycle(summary)
        index += 1
        if iterations is not None and index >= iterations:
            break
        sleep(interval_seconds)
    return results