"""One-command ETF onboarding.

Given a ticker, build a snapshot from shared FRED macro/liquidity data plus the
instrument's price history, derive a reproducible signal, run every agent, write
the standard full HTML page and persist the run/report to SQLite by date.
"""

from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..backtesting.strategies import verify_signal
from ..instruments import identify
from ..config import EngineConfig
from ..ledger import RecommendationLedger, build_recommendations
from ..orchestration.pipeline import run_analysis
from ..providers import (
    FredConnector,
    build_snapshot,
    get_price_provider,
    load_price_csv,
    make_metric,
    write_snapshot,
)
from ..providers.models import ProviderError
from ..reporting.full import build_full_report
from ..store import connect as db_connect
from ..store import save_ledger as db_save_ledger
from ..store import save_run as db_save_run

SIGNAL_FAST = 20
SIGNAL_SLOW = 50


def load_fred_snapshot(
    *,
    config_path: str | Path | None = None,
    snapshot_path: str | Path | None = None,
    api_key: str | None = None,
    timestamp: Any | None = None,
) -> dict[str, Any]:
    if snapshot_path:
        with Path(snapshot_path).open("r", encoding="utf-8") as handle:
            return json.load(handle)
    if not config_path:
        raise ProviderError("provide a FRED config or a pre-fetched FRED snapshot")
    with Path(config_path).open("r", encoding="utf-8") as handle:
        config = json.load(handle)
    connector = FredConnector(api_key=api_key)
    metrics = connector.collect(config.get("series", []))
    history: dict[str, dict[str, list[float]]] = {}
    for spec in config.get("history", []) or []:
        section = str(spec.get("section") or "liquidity")
        key = spec.get("key")
        series_id = spec.get("id")
        if not key or not series_id:
            raise ProviderError("each FRED history item requires 'key' and 'id'")
        history.setdefault(section, {})[key] = connector.history(series_id, int(spec.get("limit", 60)))
    return build_snapshot(
        metrics=metrics,
        history=history or None,
        timestamp=timestamp or config.get("timestamp"),
        dataset_id=config.get("dataset_id"),
        market=config.get("market", "GLOBAL"),
        metadata={"provider": "FRED", "currency": config.get("currency", "USD"), "data_quality": "pending"},
    )


def _bars_for(provider_name: str, ticker: str, start: str | None, end: str | None) -> list[dict[str, Any]]:
    provider = get_price_provider(provider_name)
    if provider_name in ("eastmoney", "akshare", "sina"):
        return provider.price_history(ticker, start, end)
    if provider_name == "yahoo":
        return provider.price_history(ticker)
    return provider.price_history(ticker)


def build_etf_snapshot(
    base: Mapping[str, Any],
    ticker: str,
    bars: Sequence[Mapping[str, Any]],
    *,
    name: str | None = None,
    sector: str | None = None,
    benchmark: str | None = None,
    benchmark_bars: Sequence[Mapping[str, Any]] | None = None,
    timestamp: Any | None = None,
) -> dict[str, Any]:
    if not bars:
        raise ProviderError(f"no price history for {ticker}")
    snapshot = build_snapshot(base=base, price_history={ticker: list(bars)})
    data = snapshot.setdefault("data", {})
    last = bars[-1]
    identity = identify(ticker)
    display_name = name or identity.get("official_name") or ticker
    data["equities"] = [
        {
            "ticker": ticker,
            "asset_type": identity.get("instrument_type") or "etf",
            "exchange": identity.get("exchange"),
            "currency": identity.get("currency"),
            "sector": sector or "unknown",
            "name": display_name,
            "official_name": identity.get("official_name"),
            "underlying_index": identity.get("underlying_index"),
            "identity_status": identity.get("identity_status"),
            "identity_source": identity.get("identity_source"),
            "price": make_metric(last.get("close"), last.get("date"), "market", "CNY", "daily"),
        }
    ]
    fundamentals = data.setdefault("fundamentals", {})
    fundamentals[ticker] = {
        "underlying_index": identity.get("underlying_index"),
        "aum": identity.get("aum"),
        "expense_ratio": identity.get("expense_ratio"),
        "tracking_error": identity.get("tracking_error"),
    }
    data["price_history"] = {ticker: list(bars)}
    if benchmark and benchmark_bars:
        data["price_history"][benchmark] = list(benchmark_bars)
        data["market_meta"] = {"benchmark": benchmark}

    closes = [float(bar["close"]) for bar in bars if bar.get("close") is not None]
    params = {"fast": SIGNAL_FAST, "slow": SIGNAL_SLOW}
    signal = verify_signal("ma_crossover", closes, params)
    data["signals"] = [
        {
            "ticker": ticker,
            "signal": signal["derived_signal"],
            "strategy": "ma_crossover",
            "params": params,
            "generated_at": timestamp or snapshot.get("timestamp"),
            "reference_price": make_metric(last.get("close"), last.get("date"), "market", "CNY", "daily"),
        }
    ]
    dates: list[str] = []
    if snapshot.get("timestamp"):
        dates.append(str(snapshot["timestamp"])[:10])
    if last.get("date"):
        dates.append(str(last["date"])[:10])
    for section in ("macro", "bonds", "liquidity", "commodities"):
        values = data.get(section) if isinstance(data.get(section), Mapping) else {}
        for metric in values.values():
            if isinstance(metric, Mapping) and metric.get("observation_date"):
                dates.append(str(metric["observation_date"])[:10])
    cutoff_date = max(dates) if dates else str(snapshot.get("timestamp") or "")[:10]
    snapshot["timestamp"] = f"{cutoff_date}T21:00:00Z" if cutoff_date else snapshot.get("timestamp")
    snapshot["dataset_id"] = f"{ticker}_{str(last.get('date') or '')[:10].replace('-', '')}"
    snapshot.setdefault("metadata", {})["instrument"] = display_name
    snapshot["metadata"]["data_cutoff"] = snapshot["timestamp"]
    return snapshot


def default_trade(bars: Sequence[Mapping[str, Any]], ticker: str, risk_cap: float = 0.08) -> dict[str, Any]:
    closes = [float(bar["close"]) for bar in bars if bar.get("close") is not None]
    lows = [float(bar["low"]) for bar in bars[-20:] if bar.get("low") is not None]
    if not closes:
        raise ProviderError(f"no closes for {ticker}")
    entry = closes[-1]
    stop = min(lows) if lows else entry * 0.95
    if stop >= entry * 0.995:
        stop = entry * 0.95
    distance = entry - stop
    risk = min(0.01, risk_cap * distance / entry) if entry else 0.005
    return {
        "ticker": ticker,
        "direction": "BUY",
        "entry": round(entry, 4),
        "stop_loss": round(stop, 4),
        "risk_per_trade": round(max(risk, 0.0005), 4),
    }


def run_etf(
    ticker: str,
    *,
    fred_config: str | Path | None = "config/fred.example.json",
    fred_snapshot: str | Path | None = None,
    api_key: str | None = None,
    price_provider: str = "eastmoney",
    price_csv: str | Path | None = None,
    start: str | None = None,
    end: str | None = None,
    name: str | None = None,
    sector: str | None = None,
    benchmark: str | None = None,
    capital: float = 1_000_000.0,
    portfolio: Mapping[str, Any] | None = None,
    with_trade: bool = True,
    config: EngineConfig | None = None,
    report_dir: str | Path = "reports/etf",
    html_out: str | Path | None = None,
    db_path: str | Path | None = "data/ftea.db",
    ledger_dir: str | Path = "data/ledger",
    timestamp: Any | None = None,
) -> dict[str, Any]:
    config = config or EngineConfig()
    base = load_fred_snapshot(config_path=fred_config, snapshot_path=fred_snapshot, api_key=api_key, timestamp=timestamp)
    bars = load_price_csv(price_csv) if price_csv else _bars_for(price_provider, ticker, start, end)
    benchmark_bars = None
    if benchmark:
        try:
            benchmark_bars = (
                load_price_csv(benchmark)
                if price_csv and Path(benchmark).suffix.lower() == ".csv"
                else _bars_for(price_provider, benchmark, start, end)
            )
        except ProviderError:
            benchmark_bars = None
    snapshot = build_etf_snapshot(
        base,
        ticker,
        bars,
        name=name,
        sector=sector,
        benchmark=benchmark,
        benchmark_bars=benchmark_bars,
        timestamp=timestamp,
    )

    if portfolio is not None:
        managed_portfolio = copy.deepcopy(dict(portfolio))
        managed_portfolio.setdefault("capital", capital)
        managed_portfolio.setdefault("assumed", False)
    else:
        managed_portfolio = {
            "capital": capital,
            "positions": [],
            "assumed": True,
            "risk_limits": dict(config.risk_limits),
        }
    trade = default_trade(bars, ticker) if with_trade else None
    result = run_analysis(snapshot, managed_portfolio, trade, config)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target_dir = Path(report_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    base_name = f"{ticker}-{stamp}"
    markdown_path = target_dir / f"{base_name}.md"
    json_path = target_dir / f"{base_name}.json"
    snapshot_path = target_dir / f"{base_name}-snapshot.json"
    markdown_path.write_text(result["markdown"], encoding="utf-8")
    json_path.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    snapshot_path.write_text(json.dumps(snapshot, indent=2, default=str), encoding="utf-8")

    ledger = RecommendationLedger(ledger_dir)
    rec_ids = ledger.record_many(build_recommendations(result["decision"], snapshot))
    html = build_full_report(result, snapshot, ledger.merged(), f"FTEA {name or ticker} Report")
    html_path = Path(html_out) if html_out else target_dir / f"{base_name}.html"
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(html, encoding="utf-8")

    run_id = None
    if db_path:
        connection = db_connect(db_path)
        try:
            run_id = db_save_run(connection, result, snapshot, html=html, title=f"FTEA {name or ticker} Report")
            db_save_ledger(connection, ledger_dir)
        finally:
            connection.close()

    return {
        "ticker": ticker,
        "name": name or ticker,
        "decision": result["decision"]["decision"],
        "score": result["decision"]["score"],
        "confidence": result["decision"]["confidence"],
        "data_gate": result["decision"]["data_gate"],
        "risk_gate": result["decision"]["risk_gate"],
        "audit_gate": result["decision"]["audit_gate"],
        "signal": snapshot["data"]["signals"][0]["signal"],
        "trade": trade,
        "run_id": run_id,
        "markdown": str(markdown_path),
        "json": str(json_path),
        "snapshot": str(snapshot_path),
        "html": str(html_path),
        "recommendations": rec_ids,
    }