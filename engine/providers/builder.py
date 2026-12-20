"""Assemble a standardized market snapshot from provider outputs."""

from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from .models import ProviderError, make_metric, normalize_field

SECTIONS = ("macro", "bonds", "liquidity", "commodities", "equities", "fundamentals", "price_history")


def _ensure_data(snapshot: dict[str, Any]) -> dict[str, Any]:
    data = snapshot.setdefault("data", {})
    for section in ("macro", "bonds", "liquidity", "commodities"):
        data.setdefault(section, {})
    data.setdefault("equities", [])
    data.setdefault("price_history", {})
    return data


def _coerce_entries(metrics: Iterable[Any] | None) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for item in metrics or []:
        if isinstance(item, Mapping) and "field" in item and "metric" in item:
            entries.append({"field": item["field"], "metric": item["metric"]})
        elif isinstance(item, Mapping) and "field" in item:
            entries.append(item)
        else:
            raise ProviderError("metric entries must be {field, metric} or metric records")
    return entries


def build_snapshot(
    metrics: Iterable[Any] | None = None,
    price_history: Mapping[str, list[dict[str, Any]]] | None = None,
    equities: list[dict[str, Any]] | None = None,
    history: Mapping[str, Mapping[str, Iterable[float]]] | None = None,
    timestamp: Any | None = None,
    dataset_id: str | None = None,
    market: str = "GLOBAL",
    metadata: Mapping[str, Any] | None = None,
    base: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    snapshot: dict[str, Any] = copy.deepcopy(dict(base)) if base else {}
    data = _ensure_data(snapshot)

    for entry in _coerce_entries(metrics):
        parts = normalize_field(str(entry["field"]))
        section = parts[0]
        name = ".".join(parts[1:])
        data[section][name] = entry["metric"]

    if history:
        for section, series_map in history.items():
            data.setdefault(section, {})
            existing = data[section].get("history") if isinstance(data[section], dict) else None
            merged = dict(existing) if isinstance(existing, Mapping) else {}
            merged.update({key: [float(value) for value in values] for key, values in series_map.items()})
            data[section]["history"] = merged

    if price_history:
        for ticker, bars in price_history.items():
            data["price_history"][ticker] = list(bars)

    if equities:
        data["equities"] = list(equities)
    elif price_history:
        existing = {item.get("ticker") for item in data["equities"] if isinstance(item, Mapping)}
        for ticker, bars in price_history.items():
            if ticker in existing or not bars:
                continue
            last = bars[-1]
            data["equities"].append(
                {
                    "ticker": ticker,
                    "asset_type": "etf",
                    "price": make_metric(last.get("close"), last.get("date"), "price_history", "USD", "daily"),
                }
            )

    now = datetime.now(timezone.utc)
    snapshot.setdefault("dataset_id", dataset_id or f"snapshot_{now.strftime('%Y%m%d')}")
    snapshot.setdefault("timestamp", timestamp or now.isoformat().replace("+00:00", "Z"))
    snapshot.setdefault("market", market)
    snapshot.setdefault("metadata", dict(metadata or {"provider": "built", "currency": "USD", "data_quality": "pending"}))
    return snapshot


def write_snapshot(snapshot: Mapping[str, Any], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(dict(snapshot), indent=2), encoding="utf-8")
    return target