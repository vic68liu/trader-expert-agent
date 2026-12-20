"""Deterministic technical indicators.

All functions take plain sequences and return ``None`` where there is not
enough data. The LLM layer must interpret these values, never invent them.
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence


def _floats(values: Iterable[float | int | None]) -> list[float]:
    out: list[float] = []
    for value in values:
        if value is None:
            continue
        if isinstance(value, bool):
            continue
        try:
            out.append(float(value))
        except (TypeError, ValueError):
            continue
    return out


def sma(values: Sequence[float | None], period: int) -> list[float | None]:
    data = _floats(values)
    result: list[float | None] = [None] * len(data)
    if period <= 0 or len(data) < period:
        return result
    window_sum = sum(data[:period])
    result[period - 1] = window_sum / period
    for index in range(period, len(data)):
        window_sum += data[index] - data[index - period]
        result[index] = window_sum / period
    return result


def ema(values: Sequence[float | None], period: int) -> list[float | None]:
    data = _floats(values)
    result: list[float | None] = [None] * len(data)
    if period <= 0 or len(data) < period:
        return result
    multiplier = 2.0 / (period + 1.0)
    seed = sum(data[:period]) / period
    result[period - 1] = seed
    previous = seed
    for index in range(period, len(data)):
        previous = (data[index] - previous) * multiplier + previous
        result[index] = previous
    return result


def rsi_series(values: Sequence[float | None], period: int = 14) -> list[float | None]:
    data = _floats(values)
    result: list[float | None] = [None] * len(data)
    if period <= 0 or len(data) <= period:
        return result
    gains = 0.0
    losses = 0.0
    for index in range(1, period + 1):
        change = data[index] - data[index - 1]
        if change >= 0:
            gains += change
        else:
            losses -= change
    avg_gain = gains / period
    avg_loss = losses / period
    result[period] = _rsi_value(avg_gain, avg_loss)
    for index in range(period + 1, len(data)):
        change = data[index] - data[index - 1]
        gain = max(change, 0.0)
        loss = max(-change, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        result[index] = _rsi_value(avg_gain, avg_loss)
    return result


def _rsi_value(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def rsi(values: Sequence[float | None], period: int = 14) -> float | None:
    series = rsi_series(values, period)
    for value in reversed(series):
        if value is not None:
            return value
    return None


def macd(
    values: Sequence[float | None],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> dict[str, float | None]:
    data = _floats(values)
    if len(data) < slow:
        return {"macd": None, "signal": None, "histogram": None}
    fast_ema = ema(data, fast)
    slow_ema = ema(data, slow)
    line = [None if (f is None or s is None) else f - s for f, s in zip(fast_ema, slow_ema)]
    compact = [value for value in line if value is not None]
    signal_series = ema(compact, signal)
    signal_value = next((value for value in reversed(signal_series) if value is not None), None)
    macd_value = next((value for value in reversed(line) if value is not None), None)
    histogram = None if macd_value is None or signal_value is None else macd_value - signal_value
    return {"macd": macd_value, "signal": signal_value, "histogram": histogram}


def true_range(high: Sequence[float | None], low: Sequence[float | None], close: Sequence[float | None]) -> list[float | None]:
    highs = _floats(high)
    lows = _floats(low)
    closes = _floats(close)
    length = min(len(highs), len(lows), len(closes))
    result: list[float | None] = [None] * length
    for index in range(length):
        if index == 0:
            result[index] = highs[index] - lows[index]
            continue
        previous_close = closes[index - 1]
        result[index] = max(
            highs[index] - lows[index],
            abs(highs[index] - previous_close),
            abs(lows[index] - previous_close),
        )
    return result


def atr(
    high: Sequence[float | None],
    low: Sequence[float | None],
    close: Sequence[float | None],
    period: int = 14,
) -> float | None:
    ranges = [value for value in true_range(high, low, close) if value is not None]
    if period <= 0 or len(ranges) < period:
        return None
    value = sum(ranges[:period]) / period
    for index in range(period, len(ranges)):
        value = (value * (period - 1) + ranges[index]) / period
    return value


def bollinger(values: Sequence[float | None], period: int = 20, deviations: float = 2.0) -> dict[str, float | None]:
    data = _floats(values)
    if len(data) < period:
        return {"middle": None, "upper": None, "lower": None, "bandwidth": None}
    window = data[-period:]
    middle = sum(window) / period
    variance = sum((value - middle) ** 2 for value in window) / period
    stdev = math.sqrt(variance)
    upper = middle + deviations * stdev
    lower = middle - deviations * stdev
    bandwidth = None if middle == 0 else (upper - lower) / middle * 100.0
    return {"middle": middle, "upper": upper, "lower": lower, "bandwidth": bandwidth}


def obv(close: Sequence[float | None], volume: Sequence[float | None]) -> list[float | None]:
    closes = _floats(close)
    volumes = _floats(volume)
    length = min(len(closes), len(volumes))
    result: list[float | None] = [None] * length
    if length == 0:
        return result
    running = 0.0
    result[0] = running
    for index in range(1, length):
        if closes[index] > closes[index - 1]:
            running += volumes[index]
        elif closes[index] < closes[index - 1]:
            running -= volumes[index]
        result[index] = running
    return result


def relative_strength(asset: Sequence[float | None], benchmark: Sequence[float | None], lookback: int = 20) -> float | None:
    asset_values = _floats(asset)
    benchmark_values = _floats(benchmark)
    if len(asset_values) <= lookback or len(benchmark_values) <= lookback:
        return None
    asset_return = asset_values[-1] / asset_values[-1 - lookback] - 1.0
    benchmark_return = benchmark_values[-1] / benchmark_values[-1 - lookback] - 1.0
    return (asset_return - benchmark_return) * 100.0


def support_resistance(
    high: Sequence[float | None],
    low: Sequence[float | None],
    close: Sequence[float | None],
    lookback: int = 60,
    window: int = 3,
) -> dict[str, list[float]]:
    highs = _floats(high)[-lookback:]
    lows = _floats(low)[-lookback:]
    closes = _floats(close)[-lookback:]
    length = min(len(highs), len(lows), len(closes))
    supports: list[float] = []
    resistances: list[float] = []
    for index in range(window, length - window):
        neighbors_low = lows[index - window : index + window + 1]
        neighbors_high = highs[index - window : index + window + 1]
        if lows[index] == min(neighbors_low):
            supports.append(lows[index])
        if highs[index] == max(neighbors_high):
            resistances.append(highs[index])
    price = closes[-1] if closes else None
    if price is not None:
        supports = sorted({round(value, 4) for value in supports if value < price}, reverse=True)[:3]
        resistances = sorted({round(value, 4) for value in resistances if value > price})[:3]
    return {"support": supports, "resistance": resistances}