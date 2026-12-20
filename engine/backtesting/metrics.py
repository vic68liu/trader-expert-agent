"""Performance metrics for backtests and recommendation ledgers."""

from __future__ import annotations

import math
from typing import Sequence

from ..portfolio.risk import max_drawdown, returns_from_prices


def total_return(equity: Sequence[float]) -> float | None:
    clean = [value for value in equity if value is not None]
    if len(clean) < 2 or clean[0] == 0:
        return None
    return clean[-1] / clean[0] - 1.0


def cagr(equity: Sequence[float], periods_per_year: int = 252) -> float | None:
    clean = [value for value in equity if value is not None]
    if len(clean) < 2 or clean[0] <= 0 or clean[-1] <= 0:
        return None
    years = (len(clean) - 1) / periods_per_year
    if years <= 0:
        return None
    return (clean[-1] / clean[0]) ** (1.0 / years) - 1.0


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _std(values: Sequence[float]) -> float | None:
    if len(values) < 2:
        return None
    average = sum(values) / len(values)
    variance = sum((value - average) ** 2 for value in values) / (len(values) - 1)
    return math.sqrt(variance) if variance >= 0 else None


def sharpe(returns: Sequence[float], risk_free: float = 0.0, periods_per_year: int = 252) -> float | None:
    clean = [value for value in returns if value is not None]
    if len(clean) < 2:
        return None
    excess = [value - risk_free / periods_per_year for value in clean]
    mean_value = _mean(excess)
    stdev = _std(excess)
    if mean_value is None or not stdev:
        return None
    return mean_value / stdev * math.sqrt(periods_per_year)


def sortino(returns: Sequence[float], risk_free: float = 0.0, periods_per_year: int = 252) -> float | None:
    clean = [value - risk_free / periods_per_year for value in returns if value is not None]
    if len(clean) < 2:
        return None
    mean_value = _mean(clean)
    downside = [value for value in clean if value < 0]
    if mean_value is None or not downside:
        return None
    downside_dev = math.sqrt(sum(value ** 2 for value in downside) / len(downside))
    if downside_dev == 0:
        return None
    return mean_value / downside_dev * math.sqrt(periods_per_year)


def calmar(equity: Sequence[float], periods_per_year: int = 252) -> float | None:
    growth = cagr(equity, periods_per_year)
    drawdown = max_drawdown(equity)["max_drawdown"]
    if growth is None or not drawdown:
        return None
    return growth / abs(drawdown)


def trade_stats(trades: Sequence[float]) -> dict[str, float | int | None]:
    clean = [value for value in trades if value is not None]
    if not clean:
        return {
            "trades": 0,
            "win_rate": None,
            "profit_factor": None,
            "expectancy": None,
            "average_return": None,
        }
    wins = [value for value in clean if value > 0]
    losses = [value for value in clean if value < 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = None
    if gross_loss > 0:
        profit_factor = gross_profit / gross_loss
    elif gross_profit > 0:
        profit_factor = float("inf")
    return {
        "trades": len(clean),
        "win_rate": len(wins) / len(clean),
        "profit_factor": profit_factor,
        "expectancy": sum(clean) / len(clean),
        "average_return": sum(clean) / len(clean),
    }


def turnover(positions: Sequence[int]) -> float | None:
    if len(positions) < 2:
        return None
    changes = sum(1 for index in range(1, len(positions)) if positions[index] != positions[index - 1])
    return changes / (len(positions) - 1)


def performance(
    equity: Sequence[float],
    trades: Sequence[float] | None = None,
    positions: Sequence[int] | None = None,
    periods_per_year: int = 252,
) -> dict[str, float | int | None]:
    clean = [value for value in equity if value is not None]
    returns = [
        clean[index] / clean[index - 1] - 1.0
        for index in range(1, len(clean))
        if clean[index - 1]
    ]
    stats = trade_stats(trades or [])
    drawdown = max_drawdown(clean)
    result: dict[str, float | int | None] = {
        "total_return": None if total_return(clean) is None else round(total_return(clean), 6),
        "cagr": None if cagr(clean, periods_per_year) is None else round(cagr(clean, periods_per_year), 6),
        "sharpe": None if sharpe(returns, periods_per_year=periods_per_year) is None else round(sharpe(returns, periods_per_year=periods_per_year), 4),
        "sortino": None if sortino(returns, periods_per_year=periods_per_year) is None else round(sortino(returns, periods_per_year=periods_per_year), 4),
        "calmar": None if calmar(clean, periods_per_year) is None else round(calmar(clean, periods_per_year), 4),
        "max_drawdown": drawdown["max_drawdown"],
        "turnover": None if turnover(positions or []) is None else round(turnover(positions or []), 4),
        "periods": len(clean) - 1,
    }
    result.update(stats)
    return result


def price_performance(prices: Sequence[float], positions: Sequence[int] | None = None) -> dict[str, float | int | None]:
    equity = [1.0]
    for value in returns_from_prices(prices):
        equity.append(equity[-1] * (1.0 + value))
    return performance(equity, positions=positions)