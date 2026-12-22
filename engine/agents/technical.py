"""Technical agent: multi-timeframe trend, momentum and timing."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from ..contracts import DIRECTION_NEGATIVE, DIRECTION_NEUTRAL, DIRECTION_POSITIVE, add_evidence, new_report
from ..indicators.technical import (
    atr,
    bollinger,
    macd,
    rsi,
    sma,
    support_resistance,
)
from ._helpers import (
    closes as price_closes,
    equity_entries,
    price_history,
    resample_closes,
)

TREND_SCORE = {
    "strong_bullish": 1.0,
    "bullish": 0.5,
    "neutral": 0.0,
    "bearish": -0.5,
    "strong_bearish": -1.0,
    "unknown": 0.0,
}


def _trend_label(price: float | None, fast: float | None, medium: float | None, slow: float | None) -> str:
    if price is None or fast is None or medium is None:
        return "unknown"
    if slow is not None and price > fast > medium > slow:
        return "strong_bullish"
    if price > medium and fast > medium:
        return "bullish"
    if slow is not None and price < fast < medium < slow:
        return "strong_bearish"
    if price < medium:
        return "bearish"
    return "neutral"


def _last_defined(values: Sequence[float | None]) -> float | None:
    for value in reversed(values):
        if value is not None:
            return value
    return None


def _trend_for(closes_series: list[float], fast: int, medium: int, slow: int) -> str:
    if not closes_series:
        return "unknown"
    fast_ma = _last_defined(sma(closes_series, fast))
    medium_ma = _last_defined(sma(closes_series, medium))
    slow_ma = _last_defined(sma(closes_series, slow))
    return _trend_label(closes_series[-1], fast_ma, medium_ma, slow_ma)


def _bias(actual_highs: list[float], actual_lows: list[float], actual_closes: list[float]) -> tuple[list[float], list[float], list[float]]:
    highs = actual_highs or actual_closes
    lows = actual_lows or actual_closes
    length = min(len(highs), len(lows), len(actual_closes))
    return highs[-length:], lows[-length:], actual_closes[-length:]


def _analyze_ticker(snapshot: Mapping[str, Any], ticker: str) -> dict[str, Any]:
    bars = price_history(snapshot, ticker)
    daily_closes = price_closes(snapshot, ticker)
    highs: list[float] = []
    lows: list[float] = []
    volumes: list[float] = []
    for bar in bars:
        high = bar.get("high")
        low = bar.get("low")
        volume = bar.get("volume")
        if isinstance(high, (int, float)) and not isinstance(high, bool):
            highs.append(float(high))
        if isinstance(low, (int, float)) and not isinstance(low, bool):
            lows.append(float(low))
        if isinstance(volume, (int, float)) and not isinstance(volume, bool):
            volumes.append(float(volume))

    if len(daily_closes) < 2:
        return {
            "ticker": ticker,
            "trend": {"daily": "unknown", "weekly": "unknown", "monthly": "unknown"},
            "indicators": {},
            "momentum": "unknown",
            "volatility": "unknown",
            "support_levels": [],
            "resistance_levels": [],
            "entry_conditions": [],
            "exit_conditions": [],
            "score": 0.0,
            "limitations": ["insufficient price history"],
        }

    ma20 = sma(daily_closes, 20)
    ma50 = sma(daily_closes, 50)
    ma200 = sma(daily_closes, 200)
    rsi14 = rsi(daily_closes, 14)
    macd_value = macd(daily_closes)
    bb = bollinger(daily_closes, 20)
    high_s, low_s, close_s = _bias(highs, lows, daily_closes)
    atr14 = atr(high_s, low_s, close_s, 14) if len(close_s) > 14 else None

    daily_trend = _trend_label(daily_closes[-1], _last_defined(ma20), _last_defined(ma50), _last_defined(ma200))
    weekly_trend = _trend_for(resample_closes(daily_closes, 5), 4, 10, 30)
    monthly_trend = _trend_for(resample_closes(daily_closes, 21), 3, 6, 12)

    histogram = macd_value.get("histogram")
    if rsi14 is not None and histogram is not None:
        if rsi14 >= 55 and histogram > 0:
            momentum = DIRECTION_POSITIVE
        elif rsi14 <= 45 and histogram < 0:
            momentum = DIRECTION_NEGATIVE
        else:
            momentum = DIRECTION_NEUTRAL
    else:
        momentum = "unknown"

    price = daily_closes[-1]
    atr_pct = None if atr14 is None or price == 0 else atr14 / price * 100.0
    if atr_pct is None:
        volatility = "unknown"
    elif atr_pct > 3.0:
        volatility = "high"
    elif atr_pct > 1.5:
        volatility = "moderate"
    else:
        volatility = "low"

    levels = support_resistance(high_s, low_s, close_s)

    entry_conditions: list[str] = []
    exit_conditions: list[str] = []
    notes: list[str] = []
    bullish = daily_trend in ("bullish", "strong_bullish")
    bearish = daily_trend in ("bearish", "strong_bearish")
    all_bearish = bearish and weekly_trend in ("bearish", "strong_bearish") and monthly_trend in ("bearish", "strong_bearish")

    if all_bearish:
        entry_conditions.append("Avoid new long positions: daily, weekly and monthly trends are all bearish")
        entry_conditions.append("Reassess only after a close above MA20, then MA50, with above-average volume")
    elif levels["resistance"]:
        entry_conditions.append(f"Buy only on a confirmed close above resistance {levels['resistance'][0]} with above-average volume")
    if bullish and levels["support"]:
        entry_conditions.append(f"Buy a pullback toward support {levels['support'][0]} while the trend stays intact")
    if levels["support"]:
        exit_conditions.append(f"Exit on a confirmed close below support {levels['support'][0]}")
    ma200_value = _last_defined(ma200)
    price_value = daily_closes[-1]
    if ma200_value is not None and price_value > ma200_value:
        exit_conditions.append(f"Exit on a close below MA200 {round(ma200_value, 2)}")
    if rsi14 is not None and rsi14 > 70 and bullish:
        entry_conditions.append("Avoid chasing: RSI is overbought")
    if rsi14 is not None and rsi14 < 30 and bearish:
        notes.append("RSI is oversold inside a bearish trend; oversold can persist and is not a buy signal")
    if bearish and levels["support"] and price_value < levels["support"][0]:
        notes.append("Price is already below the nearest support level; treat it as an invalidation, not a new entry")

    trend_component = TREND_SCORE.get(daily_trend, 0.0) * 0.6
    momentum_component = {
        DIRECTION_POSITIVE: 0.3,
        DIRECTION_NEUTRAL: 0.0,
        DIRECTION_NEGATIVE: -0.3,
    }.get(momentum, 0.0)
    weekly_component = TREND_SCORE.get(weekly_trend, 0.0) * 0.1
    score = trend_component + momentum_component + weekly_component

    entry = next((item for item in equity_entries(snapshot) if item.get("ticker") == ticker), {})
    price_meta = entry.get("price") if isinstance(entry.get("price"), Mapping) else {}
    price_source = price_meta.get("source") or "unknown"
    price_date = price_meta.get("observation_date")
    identity_status = entry.get("identity_status") or "UNVERIFIED"
    analysis_scope = "FORMAL" if identity_status == "VERIFIED" else "DIAGNOSTIC_ONLY"

    return {
        "ticker": ticker,
        "price": price,
        "price_source": price_source,
        "price_observation_date": price_date,
        "adjustment": "unknown",
        "identity_status": identity_status,
        "analysis_scope": analysis_scope,
        "trend": {"daily": daily_trend, "weekly": weekly_trend, "monthly": monthly_trend},
        "indicators": {
            "rsi14": None if rsi14 is None else round(rsi14, 2),
            "macd": None if macd_value["macd"] is None else round(macd_value["macd"], 4),
            "macd_signal": None if macd_value["signal"] is None else round(macd_value["signal"], 4),
            "macd_histogram": None if histogram is None else round(histogram, 4),
            "ma20": None if _last_defined(ma20) is None else round(_last_defined(ma20), 2),
            "ma50": None if _last_defined(ma50) is None else round(_last_defined(ma50), 2),
            "ma200": None if ma200_value is None else round(ma200_value, 2),
            "atr14": None if atr14 is None else round(atr14, 4),
            "atr_pct": None if atr_pct is None else round(atr_pct, 2),
            "bollinger": {
                "middle": None if bb["middle"] is None else round(bb["middle"], 2),
                "upper": None if bb["upper"] is None else round(bb["upper"], 2),
                "lower": None if bb["lower"] is None else round(bb["lower"], 2),
                "bandwidth": None if bb["bandwidth"] is None else round(bb["bandwidth"], 2),
            },
        },
        "momentum": momentum,
        "volatility": volatility,
        "support_levels": levels["support"],
        "resistance_levels": levels["resistance"],
        "entry_conditions": entry_conditions,
        "exit_conditions": exit_conditions,
        "notes": notes,
        "score": round(max(-1.0, min(1.0, score)), 3),
        "score_components": {
            "daily_trend": round(trend_component, 3),
            "momentum": round(momentum_component, 3),
            "weekly_trend": round(weekly_component, 3),
        },
        "limitations": [],
    }


def analyze(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    report = new_report("technical_agent", snapshot)
    entries = equity_entries(snapshot)
    tickers: list[str] = []
    for entry in entries:
        ticker = entry.get("ticker")
        if isinstance(ticker, str) and price_closes(snapshot, ticker):
            tickers.append(ticker)
    if not tickers:
        tickers = [ticker for ticker in (["SPY"] if price_closes(snapshot, "SPY") else [])]

    if not tickers:
        report.status = "insufficient_data"
        report.confidence = 0.0
        report.limitations.append("no price history supplied for technical analysis")
        report.extra.update(
            {
                "ticker": None,
                "trend": {"daily": "unknown", "weekly": "unknown", "monthly": "unknown"},
                "indicators": {},
                "momentum": "unknown",
                "volatility": "unknown",
                "support_levels": [],
                "resistance_levels": [],
                "entry_conditions": [],
                "exit_conditions": [],
                "technical_score": 0.0,
                "assets": [],
            }
        )
        return report.to_dict()

    assets = [_analyze_ticker(snapshot, ticker) for ticker in tickers]
    primary = max(assets, key=lambda item: len(price_closes(snapshot, item["ticker"])))
    score = sum(item["score"] for item in assets) / len(assets)
    bars = len(price_closes(snapshot, primary["ticker"]))
    confidence = 0.5 + 0.4 * min(1.0, bars / 200.0)
    if primary.get("price_source") in (None, "unknown"):
        confidence = min(confidence, 0.75)
        report.limitations.append("price source metadata is missing; technical confidence capped")
    if primary.get("adjustment") in (None, "unknown"):
        confidence = min(confidence, 0.80)
        report.limitations.append("price adjustment (qfq/hfq/none) is unknown; confidence capped at 0.80")
    report.confidence = round(confidence, 2)
    report.extra["confidence_basis"] = [
        f"{bars} bars",
        f"price source {primary.get('price_source')}",
        "adjustment metadata unavailable",
    ]
    diagnostic_only = primary.get("analysis_scope") == "DIAGNOSTIC_ONLY"
    if diagnostic_only:
        report.limitations.append("instrument identity is unverified; technical analysis is DIAGNOSTIC_ONLY")
    report.data_quality = "verified" if primary["limitations"] == [] else "partial"

    for item in assets:
        add_evidence(
            report,
            f"{item['ticker']} daily trend {item['trend']['daily']}, momentum {item['momentum']}",
            calculation=f"score={item['score']}",
        )
        if item["trend"]["daily"] != item["trend"]["weekly"]:
            report.risks.append(
                f"{item['ticker']} daily and weekly trends disagree ({item['trend']['daily']} vs {item['trend']['weekly']})."
            )
        for note in item.get("notes", []):
            report.risks.append(f"{item['ticker']}: {note}")

    report.findings.append(
        f"Overall technical stance {primary['trend']['daily']} with {primary['momentum']} momentum and {primary['volatility']} volatility."
    )
    report.watch_indicators.extend(["rsi14", "macd", "ma50", "ma200", "atr14"])

    report.extra.update(
        {
            "ticker": primary["ticker"],
            "diagnostic_only": diagnostic_only,
            "analysis_scope": primary.get("analysis_scope"),
            "identity_status": primary.get("identity_status"),
            "price": primary.get("price"),
            "price_source": primary.get("price_source"),
            "price_observation_date": primary.get("price_observation_date"),
            "adjustment": primary.get("adjustment"),
            "trend": primary["trend"],
            "indicators": primary["indicators"],
            "momentum": primary["momentum"],
            "volatility": primary["volatility"],
            "support_levels": primary["support_levels"],
            "resistance_levels": primary["resistance_levels"],
            "entry_conditions": primary["entry_conditions"],
            "exit_conditions": primary["exit_conditions"],
            "notes": primary.get("notes", []),
            "technical_score": round(max(-1.0, min(1.0, score)), 3),
            "score_evidence": primary.get("score_components"),
            "indicator_params": {"ma": [20, 50, 200], "rsi": 14, "macd": [12, 26, 9], "atr": 14, "bollinger": [20, 2]},
            "assets": assets,
        }
    )
    return report.to_dict()