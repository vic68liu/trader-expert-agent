"""Long-only backtest simulation and reference strategies.

Signals are acted on one bar after they are generated to avoid look-ahead bias.
"""

from __future__ import annotations

from typing import Sequence

from ..indicators.technical import rsi_series, sma


def _clean(values: Sequence[float | None]) -> list[float]:
    return [float(value) for value in values if value is not None]


def simulate(prices: Sequence[float | None], signals: Sequence[int | None], cost_bps: float = 5.0) -> dict[str, object]:
    closes = _clean(prices)
    length = min(len(closes), len(signals))
    closes = closes[:length]
    signals = list(signals[:length])
    if length < 2:
        return {"equity_curve": [1.0], "trades": [], "positions": [0], "signal_series": signals}

    cost = cost_bps / 10_000.0
    position = 0
    entry_price: float | None = None
    equity = [1.0]
    positions = [0]
    trades: list[float] = []

    for index in range(1, length):
        desired = 1 if signals[index - 1] == 1 else 0
        bar_return = closes[index] / closes[index - 1] - 1.0
        pnl = position * bar_return
        change_cost = 0.0
        if desired != position:
            change_cost = cost
            if desired == 1:
                entry_price = closes[index]
            elif entry_price is not None:
                trades.append(closes[index] / entry_price - 1.0 - cost)
                entry_price = None
            position = desired
        equity.append(equity[-1] * (1.0 + pnl - change_cost))
        positions.append(position)

    if position == 1 and entry_price is not None:
        trades.append(closes[-1] / entry_price - 1.0 - cost)

    return {
        "equity_curve": [round(value, 6) for value in equity],
        "trades": [round(value, 6) for value in trades],
        "positions": positions,
        "signal_series": signals,
    }


def ma_crossover(
    prices: Sequence[float | None],
    fast: int = 50,
    slow: int = 200,
    cost_bps: float = 5.0,
) -> dict[str, object]:
    closes = _clean(prices)
    fast_ma = sma(closes, fast)
    slow_ma = sma(closes, slow)
    signals: list[int | None] = []
    for fast_value, slow_value in zip(fast_ma, slow_ma):
        if fast_value is None or slow_value is None:
            signals.append(None)
        else:
            signals.append(1 if fast_value > slow_value else 0)
    result = simulate(closes, signals, cost_bps)
    result["strategy"] = "ma_crossover"
    result["params"] = {"fast": fast, "slow": slow, "cost_bps": cost_bps}
    return result


def rsi_reversion(
    prices: Sequence[float | None],
    period: int = 14,
    buy_below: float = 30.0,
    sell_above: float = 70.0,
    cost_bps: float = 5.0,
) -> dict[str, object]:
    closes = _clean(prices)
    rsi_values = rsi_series(closes, period)
    signals: list[int | None] = []
    holding = 0
    for value in rsi_values:
        if value is None:
            signals.append(None)
            continue
        if holding == 0 and value <= buy_below:
            holding = 1
        elif holding == 1 and value >= sell_above:
            holding = 0
        signals.append(holding)
    result = simulate(closes, signals, cost_bps)
    result["strategy"] = "rsi_reversion"
    result["params"] = {"period": period, "buy_below": buy_below, "sell_above": sell_above, "cost_bps": cost_bps}
    return result


STRATEGIES = {
    "ma_crossover": ma_crossover,
    "rsi_reversion": rsi_reversion,
}


def run_strategy(name: str, prices: Sequence[float | None], params: dict | None = None) -> dict[str, object]:
    if name not in STRATEGIES:
        raise ValueError(f"unknown strategy: {name}")
    return STRATEGIES[name](prices, **(params or {}))


def verify_signal(
    name: str,
    prices: Sequence[float | None],
    params: dict | None = None,
    claimed_signal: str | None = None,
) -> dict[str, object]:
    result = run_strategy(name, prices, params)
    signals = [value for value in result.get("signal_series", []) if value is not None]
    latest = signals[-1] if signals else None
    previous = signals[-2] if len(signals) > 1 else None
    derived = "HOLD"
    if latest == 1:
        derived = "BUY"
    elif latest == 0 and previous == 1:
        derived = "SELL"
    reproducible = claimed_signal is None or claimed_signal == derived
    return {
        "strategy": name,
        "params": params or {},
        "derived_signal": derived,
        "claimed_signal": claimed_signal,
        "reproducible": reproducible,
        "latest_position": latest,
    }