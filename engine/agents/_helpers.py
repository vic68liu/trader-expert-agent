"""Shared accessors for agent inputs."""

from __future__ import annotations

from typing import Any, Mapping, Sequence


def data_section(snapshot: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if not isinstance(snapshot, Mapping):
        return {}
    data = snapshot.get("data")
    return data if isinstance(data, Mapping) else {}


def equity_entries(snapshot: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    equities = data_section(snapshot).get("equities")
    if not isinstance(equities, list):
        return []
    return [item for item in equities if isinstance(item, Mapping)]


def price_history(snapshot: Mapping[str, Any] | None, ticker: str) -> list[Mapping[str, Any]]:
    history = data_section(snapshot).get("price_history")
    if not isinstance(history, Mapping):
        fallback = data_section(snapshot).get("history")
        history = fallback if isinstance(fallback, Mapping) else {}
    bars = history.get(ticker)
    if not isinstance(bars, list):
        return []
    return [bar for bar in bars if isinstance(bar, Mapping)]


def closes(snapshot: Mapping[str, Any] | None, ticker: str) -> list[float]:
    values: list[float] = []
    for bar in price_history(snapshot, ticker):
        value = bar.get("close")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            values.append(float(value))
    return values


def series(snapshot: Mapping[str, Any] | None, ticker: str, field: str) -> list[float]:
    values: list[float] = []
    for bar in price_history(snapshot, ticker):
        value = bar.get(field)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            values.append(float(value))
    return values


def liquidity_history(snapshot: Mapping[str, Any] | None, key: str) -> list[float]:
    liquidity = data_section(snapshot).get("liquidity")
    if not isinstance(liquidity, Mapping):
        return []
    history = liquidity.get("history")
    if not isinstance(history, Mapping):
        return []
    values = history.get(key)
    if not isinstance(values, list):
        return []
    return [float(value) for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]


def bond_history(snapshot: Mapping[str, Any] | None, key: str) -> list[float]:
    bonds = data_section(snapshot).get("bonds")
    if not isinstance(bonds, Mapping):
        return []
    history = bonds.get("history")
    if not isinstance(history, Mapping):
        return []
    values = history.get(key)
    if not isinstance(values, list):
        return []
    return [float(value) for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]


def signals(snapshot: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    items = data_section(snapshot).get("signals")
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, Mapping)]


def fundamentals(snapshot: Mapping[str, Any] | None, ticker: str) -> Mapping[str, Any]:
    section = data_section(snapshot).get("fundamentals")
    if not isinstance(section, Mapping):
        return {}
    entry = section.get(ticker)
    return entry if isinstance(entry, Mapping) else {}


def numeric(mapping: Mapping[str, Any], key: str) -> float | None:
    value = mapping.get(key)
    if isinstance(value, Mapping):
        value = value.get("value")
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def index_snapshot(snapshot: Mapping[str, Any] | None) -> Mapping[str, Any]:
    data = data_section(snapshot)
    market = data.get("market")
    return market if isinstance(market, Mapping) else {}


def benchmark_ticker(snapshot: Mapping[str, Any] | None, default: str = "SPY") -> str:
    metadata = data_section(snapshot).get("market_meta")
    if isinstance(metadata, Mapping) and isinstance(metadata.get("benchmark"), str):
        return metadata["benchmark"]
    return default


def recent_change(values: Sequence[float], lookback: int) -> float | None:
    if len(values) <= lookback or values[-1 - lookback] == 0:
        return None
    return (values[-1] / values[-1 - lookback] - 1.0) * 100.0


def resample_closes(values: Sequence[float], step: int) -> list[float]:
    if step <= 1:
        return list(values)
    sampled = list(values[::step])
    if values and (not sampled or sampled[-1] != values[-1]):
        sampled.append(values[-1])
    return sampled