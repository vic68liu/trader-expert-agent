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


STOCK_EVIDENCE = ("pe", "forward_pe", "revenue_growth", "earnings_growth", "roe", "debt_equity", "free_cash_flow_margin")
ETF_PROFILE = ("aum", "expense_ratio", "tracking_error")


def _has_evidence(fund: Mapping[str, Any], asset_type: str) -> bool:
    if asset_type == "etf":
        return bool(fund.get("underlying_index")) and any(fund.get(key) not in (None, "") for key in ETF_PROFILE)
    return any(numeric(fund, key) is not None for key in STOCK_EVIDENCE)


def analyze(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    report = new_report("equity_agent", snapshot)
    entries = equity_entries(snapshot)
    benchmark = benchmark_ticker(snapshot)
    benchmark_closes = closes(snapshot, benchmark)

    if not entries:
        report.status = "insufficient_data"
        report.confidence = 0.0
        report.limitations.append("no equity universe supplied")
        report.extra.update(
            {
                "market_outlook": "unknown",
                "sector_analysis": [],
                "assets": [],
                "fundamental_score": None,
                "evidence_coverage": 0.0,
            }
        )
        return report.to_dict()

    assets: list[dict[str, Any]] = []
    scores: list[float] = []
    sector_scores: dict[str, list[float]] = {}
    sufficient = 0

    for entry in entries:
        ticker = str(entry.get("ticker") or "")
        if not ticker:
            continue
        fund = fundamentals(snapshot, ticker)
        asset_type = str(entry.get("asset_type") or "unknown")
        identity_status = str(entry.get("identity_status") or "UNVERIFIED")
        identity_ok = identity_status == "VERIFIED"
        evidence_ok = identity_ok and _has_evidence(fund, asset_type)
        pe = numeric(fund, "pe")
        valuation = _valuation(pe)
        quality = _quality(fund)
        growth = _growth(fund)
        ticker_closes = closes(snapshot, ticker)
        rs = relative_strength(ticker_closes, benchmark_closes) if benchmark_closes and ticker_closes else None
        sector = str(entry.get("sector") or "unknown")

        asset: dict[str, Any] = {
            "ticker": ticker,
            "asset_type": asset_type,
            "exchange": entry.get("exchange"),
            "name": entry.get("name"),
            "official_name": entry.get("official_name"),
            "underlying_index": entry.get("underlying_index"),
            "identity_status": identity_status,
            "sector": sector,
            "instrument_identity_ok": identity_ok,
            "fundamental_quality": quality if evidence_ok else "unknown",
            "valuation": valuation,
            "growth": growth,
            "relative_strength": "unknown" if rs is None else ("positive" if rs > 0 else "negative"),
            "relative_strength_pct": None if rs is None else round(rs, 2),
            "evidence": "sufficient" if evidence_ok else "insufficient",
            "investment_outlook": "insufficient" if not evidence_ok else _outlook(valuation, quality, growth, rs),
            "risks": [],
            "score": None,
        }
        if not identity_ok:
            asset["risks"].append("instrument identity is not verified by the instrument master")
        if not evidence_ok:
            asset["risks"].append("no valuation/growth (stock) or index+AUM/expense/tracking (ETF) evidence")
            assets.append(asset)
            continue

        sufficient += 1
        score = VALUATION_SCORE.get(valuation, 0.0)
        score += {"high": 0.35, "low": -0.35}.get(quality, 0.0)
        score += {"strong": 0.3, "contracting": -0.3}.get(growth, 0.0)
        if rs is not None:
            score += 0.2 if rs > 2 else -0.2 if rs < -2 else 0.0
        scores.append(score)
        sector_scores.setdefault(sector, []).append(score)
        asset["score"] = round(score, 3)
        if valuation in ("expensive", "very_expensive"):
            asset["risks"].append("valuation is stretched relative to earnings")
        if quality == "low":
            asset["risks"].append("balance-sheet or profitability quality is weak")
        if growth == "contracting":
            asset["risks"].append("fundamentals are contracting")
        assets.append(asset)

    if sufficient == 0:
        market_outlook = "unknown"
        fundamental_score = None
        average_score = None
        report.status = "insufficient_data"
        report.confidence = 0.0
        report.limitations.append(
            "no valuation, growth or ETF profile for any instrument; equity research cannot be completed"
        )
        report.findings.append("Equity evidence is insufficient; no neutral score is asserted.")
    else:
        average_score = sum(scores) / len(scores)
        fundamental_score = average_score
        label = strength_label(average_score)
        market_outlook = DIRECTION_POSITIVE if "bullish" in label else DIRECTION_NEGATIVE if "bearish" in label else DIRECTION_NEUTRAL
        report.confidence = round(0.3 + 0.5 * (sufficient / len(assets)), 2)
        report.findings.append(
            f"Equity outlook {market_outlook}; average fundamental score {average_score:+.2f} "
            f"across {sufficient}/{len(assets)} instruments with sufficient evidence."
        )

    sector_analysis = [
        {
            "sector": sector,
            "average_score": round(sum(values) / len(values), 3),
            "outlook": DIRECTION_POSITIVE if sum(values) / len(values) > 0.15 else DIRECTION_NEGATIVE if sum(values) / len(values) < -0.15 else DIRECTION_NEUTRAL,
            "constituents": len(values),
        }
        for sector, values in sorted(sector_scores.items())
    ]

    report.data_quality = "verified" if sufficient == len(assets) and assets else "partial"
    for asset in assets:
        if asset["evidence"] == "sufficient":
            add_evidence(
                report,
                f"{asset['ticker']}: valuation={asset['valuation']}, quality={asset['fundamental_quality']}, growth={asset['growth']}",
                calculation=f"score={asset['score']}",
            )
        else:
            report.risks.append(f"{asset['ticker']}: equity evidence insufficient; excluded from the directional score.")

    report.watch_indicators.extend(["earnings_revisions", "sector_rotation", "valuation_multiples"])

    report.extra.update(
        {
            "market_outlook": market_outlook,
            "sector_analysis": sector_analysis,
            "assets": assets,
            "fundamental_score": None if fundamental_score is None else round(max(-1.0, min(1.0, fundamental_score)), 3),
            "evidence_coverage": round(sufficient / len(assets), 3) if assets else 0.0,
        }
    )
    return report.to_dict()