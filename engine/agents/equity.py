"""Equity agent: fundamental, valuation and relative-strength assessment."""

from __future__ import annotations

from typing import Any, Mapping

from ..contracts import (
    DIRECTION_NEGATIVE,
    DIRECTION_NEUTRAL,
    DIRECTION_POSITIVE,
    add_evidence,
    new_report,
    strength_label,
)
from ..indicators.technical import relative_strength
from ._helpers import (
    benchmark_ticker,
    closes,
    equity_entries,
    fundamentals,
    numeric,
)

VALUATION_SCORE = {
    "cheap": 0.5,
    "fair": 0.0,
    "expensive": -0.3,
    "very_expensive": -0.6,
    "unknown": 0.0,
}


def _valuation(pe: float | None) -> str:
    if pe is None:
        return "unknown"
    if pe < 15:
        return "cheap"
    if pe < 25:
        return "fair"
    if pe < 40:
        return "expensive"
    return "very_expensive"


def _quality(fund: Mapping[str, Any]) -> str:
    roe = numeric(fund, "roe")
    debt = numeric(fund, "debt_equity")
    margin = numeric(fund, "free_cash_flow_margin")
    points = 0
    if roe is not None:
        points += 1 if roe >= 15 else -1 if roe < 5 else 0
    if debt is not None:
        points += 1 if debt < 1.0 else -1 if debt > 2.0 else 0
    if margin is not None:
        points += 1 if margin > 0.1 else -1 if margin < 0 else 0
    if points >= 2:
        return "high"
    if points <= -2:
        return "low"
    return "moderate"


def _growth(fund: Mapping[str, Any]) -> str:
    revenue = numeric(fund, "revenue_growth")
    earnings = numeric(fund, "earnings_growth")
    values = [value for value in (revenue, earnings) if value is not None]
    if not values:
        return "unknown"
    average = sum(values) / len(values)
    if average > 12:
        return "strong"
    if average > 3:
        return "moderate"
    if average >= 0:
        return "slow"
    return "contracting"


def _outlook(valuation: str, quality: str, growth: str, rs: float | None) -> str:
    score = VALUATION_SCORE.get(valuation, 0.0)
    score += {"high": 0.35, "moderate": 0.0, "low": -0.35}.get(quality, 0.0)
    score += {"strong": 0.3, "moderate": 0.1, "slow": 0.0, "contracting": -0.3}.get(growth, 0.0)
    if rs is not None:
        score += 0.2 if rs > 2 else -0.2 if rs < -2 else 0.0
    label = strength_label(score)
    if label in ("strong_bullish", "bullish"):
        return DIRECTION_POSITIVE
    if label in ("strong_bearish", "bearish"):
        return DIRECTION_NEGATIVE
    return DIRECTION_NEUTRAL


def analyze(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    report = new_report("equity_agent", snapshot)
    entries = equity_entries(snapshot)
    benchmark = benchmark_ticker(snapshot)
    benchmark_closes = closes(snapshot, benchmark)

    if not entries:
        report.status = "insufficient_data"
        report.confidence = 0.0
        report.limitations.append("no equity universe supplied")
        report.extra.update({"market_outlook": DIRECTION_NEUTRAL, "sector_analysis": [], "assets": [], "fundamental_score": 0.0})
        return report.to_dict()

    assets: list[dict[str, Any]] = []
    scores: list[float] = []
    sector_scores: dict[str, list[float]] = {}
    covered = 0

    for entry in entries:
        ticker = str(entry.get("ticker") or "")
        if not ticker:
            continue
        fund = fundamentals(snapshot, ticker)
        if fund:
            covered += 1
        pe = numeric(fund, "pe")
        valuation = _valuation(pe)
        quality = _quality(fund)
        growth = _growth(fund)
        ticker_closes = closes(snapshot, ticker)
        rs = relative_strength(ticker_closes, benchmark_closes) if benchmark_closes and ticker_closes else None
        outlook = _outlook(valuation, quality, growth, rs)
        score = VALUATION_SCORE.get(valuation, 0.0)
        score += {"high": 0.35, "low": -0.35}.get(quality, 0.0)
        score += {"strong": 0.3, "contracting": -0.3}.get(growth, 0.0)
        if rs is not None:
            score += 0.2 if rs > 2 else -0.2 if rs < -2 else 0.0
        scores.append(score)
        sector = str(entry.get("sector") or "unknown")
        sector_scores.setdefault(sector, []).append(score)

        asset = {
            "ticker": ticker,
            "asset_type": entry.get("asset_type", "stock"),
            "sector": sector,
            "fundamental_quality": quality,
            "valuation": valuation,
            "growth": growth,
            "relative_strength": "unknown" if rs is None else ("positive" if rs > 0 else "negative"),
            "relative_strength_pct": None if rs is None else round(rs, 2),
            "investment_outlook": outlook,
            "risks": [],
            "score": round(score, 3),
        }
        if valuation in ("expensive", "very_expensive"):
            asset["risks"].append("valuation is stretched relative to earnings")
        if quality == "low":
            asset["risks"].append("balance-sheet or profitability quality is weak")
        if growth == "contracting":
            asset["risks"].append("fundamentals are contracting")
        assets.append(asset)

    average_score = sum(scores) / len(scores) if scores else 0.0
    label = strength_label(average_score)
    market_outlook = DIRECTION_POSITIVE if "bullish" in label else DIRECTION_NEGATIVE if "bearish" in label else DIRECTION_NEUTRAL

    sector_analysis = [
        {
            "sector": sector,
            "average_score": round(sum(values) / len(values), 3),
            "outlook": DIRECTION_POSITIVE if sum(values) / len(values) > 0.15 else DIRECTION_NEGATIVE if sum(values) / len(values) < -0.15 else DIRECTION_NEUTRAL,
            "constituents": len(values),
        }
        for sector, values in sorted(sector_scores.items())
    ]

    report.confidence = round(0.4 + 0.5 * (covered / len(assets) if assets else 0.0), 2)
    report.data_quality = "verified" if covered == len(assets) and assets else "partial"
    report.findings.append(
        f"Equity outlook {market_outlook}; average fundamental score {average_score:+.2f} across {len(assets)} assets."
    )
    for asset in assets:
        add_evidence(
            report,
            f"{asset['ticker']}: valuation={asset['valuation']}, quality={asset['fundamental_quality']}, growth={asset['growth']}",
            calculation=f"score={asset['score']}",
        )
        if asset["valuation"] in ("expensive", "very_expensive"):
            report.risks.append(f"{asset['ticker']} valuation is stretched.")

    report.watch_indicators.extend(["earnings_revisions", "sector_rotation", "valuation_multiples"])

    report.extra.update(
        {
            "market_outlook": market_outlook,
            "sector_analysis": sector_analysis,
            "assets": assets,
            "fundamental_score": round(max(-1.0, min(1.0, average_score)), 3),
        }
    )
    return report.to_dict()