"""Portfolio risk calculations."""

from __future__ import annotations

import math
from typing import Iterable, Mapping, Sequence

from ..contracts import percentile


def returns_from_prices(prices: Sequence[float]) -> list[float]:
    clean = [float(value) for value in prices if value is not None]
    return [
        clean[index] / clean[index - 1] - 1.0
        for index in range(1, len(clean))
        if clean[index - 1] != 0
    ]


def position_size(
    capital: float,
    risk_per_trade: float,
    entry: float,
    stop_loss: float,
) -> dict[str, float | None]:
    if capital is None or capital <= 0 or entry is None or stop_loss is None:
        return {"risk_amount": None, "quantity": None, "notional": None, "portfolio_pct": None}
    risk_amount = capital * risk_per_trade
    stop_distance = abs(entry - stop_loss)
    if stop_distance <= 0:
        return {"risk_amount": risk_amount, "quantity": None, "notional": None, "portfolio_pct": None}
    quantity = risk_amount / stop_distance
    notional = quantity * entry
    return {
        "risk_amount": round(risk_amount, 2),
        "quantity": round(quantity, 4),
        "notional": round(notional, 2),
        "portfolio_pct": round(notional / capital, 4),
    }


def equity_curve(returns: Sequence[float], start: float = 1.0) -> list[float]:
    curve = [start]
    for value in returns:
        curve.append(curve[-1] * (1.0 + value))
    return curve


def max_drawdown(equity: Sequence[float]) -> dict[str, float | None]:
    clean = [float(value) for value in equity if value is not None]
    if not clean:
        return {"max_drawdown": None, "peak": None, "trough": None}
    peak = clean[0]
    worst = 0.0
    peak_value = clean[0]
    trough_value = clean[0]
    current_peak = clean[0]
    for value in clean:
        if value > current_peak:
            current_peak = value
        drawdown = value / current_peak - 1.0 if current_peak else 0.0
        if drawdown < worst:
            worst = drawdown
            peak_value = current_peak
            trough_value = value
    return {
        "max_drawdown": round(worst, 6),
        "peak": round(peak_value, 6),
        "trough": round(trough_value, 6),
    }


def value_at_risk(returns: Sequence[float], confidence: float = 0.95, capital: float | None = None) -> dict[str, float | None]:
    clean = [value for value in returns if value is not None]
    if not clean:
        return {"var": None, "var_pct": None}
    cutoff = percentile(clean, (1.0 - confidence) * 100.0)
    if cutoff is None:
        return {"var": None, "var_pct": None}
    var_pct = max(-cutoff, 0.0)
    var = var_pct * capital if capital is not None else None
    return {"var": var, "var_pct": round(var_pct, 6)}


def expected_shortfall(returns: Sequence[float], confidence: float = 0.95, capital: float | None = None) -> dict[str, float | None]:
    clean = [value for value in returns if value is not None]
    if not clean:
        return {"expected_shortfall": None, "expected_shortfall_pct": None}
    cutoff = percentile(clean, (1.0 - confidence) * 100.0)
    if cutoff is None:
        return {"expected_shortfall": None, "expected_shortfall_pct": None}
    tail = [value for value in clean if value <= cutoff]
    if not tail:
        return {"expected_shortfall": None, "expected_shortfall_pct": None}
    es_pct = max(-sum(tail) / len(tail), 0.0)
    es = es_pct * capital if capital is not None else None
    return {"expected_shortfall": es, "expected_shortfall_pct": round(es_pct, 6)}


def _aligned(first: Sequence[float], second: Sequence[float]) -> tuple[list[float], list[float]]:
    length = min(len(first), len(second))
    if length < 2:
        return [], []
    return list(first[-length:]), list(second[-length:])


def correlation(first: Sequence[float], second: Sequence[float]) -> float | None:
    x, y = _aligned(first, second)
    if len(x) < 2:
        return None
    mean_x = sum(x) / len(x)
    mean_y = sum(y) / len(y)
    cov = sum((a - mean_x) * (b - mean_y) for a, b in zip(x, y))
    var_x = sum((a - mean_x) ** 2 for a in x)
    var_y = sum((b - mean_y) ** 2 for b in y)
    denominator = math.sqrt(var_x * var_y)
    if denominator == 0:
        return None
    return round(cov / denominator, 4)


DEFAULT_STRESS_SCENARIOS = {
    "equity_decline": {"equity": -0.20},
    "treasury_yield_shock": {"bond": -0.08},
    "usd_appreciation": {"usd": 0.08, "emerging_markets": -0.10},
    "usd_depreciation": {"usd": -0.08, "emerging_markets": 0.06},
    "oil_price_shock": {"commodity": -0.10, "equity": -0.05},
    "credit_spread_widening": {"credit": -0.12, "equity": -0.06},
    "liquidity_crisis": {"equity": -0.15, "bond": -0.03, "credit": -0.15},
    "geopolitical_shock": {"equity": -0.10, "commodity": 0.10},
}

ASSET_CLASS_ALIASES = {
    "stock": "equity",
    "etf": "equity",
    "index": "equity",
    "equity": "equity",
    "bond": "bond",
    "treasury": "bond",
    "commodity": "commodity",
    "fx": "usd",
    "currency": "usd",
    "usd": "usd",
    "credit": "credit",
    "emerging_markets": "emerging_markets",
}


def stress_test(
    exposures: Mapping[str, float],
    scenarios: Mapping[str, Mapping[str, float]] | None = None,
) -> list[dict[str, object]]:
    scenarios = scenarios or DEFAULT_STRESS_SCENARIOS
    results: list[dict[str, object]] = []
    for name, shocks in scenarios.items():
        impact = 0.0
        for asset_class, shock in shocks.items():
            impact += exposures.get(asset_class, 0.0) * shock
        results.append(
            {
                "scenario": name,
                "impact_pct": round(impact, 6),
                "shocks": dict(shocks),
            }
        )
    return results


def normalize_asset_class(asset_type: str | None) -> str:
    return ASSET_CLASS_ALIASES.get((asset_type or "").lower(), "equity")


def weighted_returns(weights: Mapping[str, float], returns_by_asset: Mapping[str, Sequence[float]]) -> list[float]:
    length = min((len(series) for series in returns_by_asset.values()), default=0)
    if length == 0:
        return []
    combined = [0.0] * length
    for ticker, weight in weights.items():
        series = returns_by_asset.get(ticker)
        if not series:
            continue
        for index in range(length):
            combined[index] += weight * series[len(series) - length + index]
    return combined


def annualized_volatility(returns: Sequence[float], periods: int = 252) -> float | None:
    clean = [value for value in returns if value is not None]
    if len(clean) < 2:
        return None
    mean_value = sum(clean) / len(clean)
    variance = sum((value - mean_value) ** 2 for value in clean) / (len(clean) - 1)
    if variance < 0:
        return None
    return math.sqrt(variance) * math.sqrt(periods)