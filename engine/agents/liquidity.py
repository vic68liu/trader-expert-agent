"""Liquidity agent: USD liquidity and capital-flow assessment."""

from __future__ import annotations

from typing import Any, Mapping

from ..contracts import (
    DIRECTION_MIXED,
    DIRECTION_NEGATIVE,
    DIRECTION_NEUTRAL,
    DIRECTION_POSITIVE,
    add_evidence,
    add_observation,
    completeness,
    new_report,
    read_metric,
)
from ._helpers import liquidity_history, recent_change

LOOKBACK = 20


def _clamp(value: float) -> float:
    return max(-1.0, min(1.0, value))


def _trend(series: list[float]) -> str:
    change = recent_change(series, min(LOOKBACK, max(len(series) - 1, 1)))
    if change is None:
        return "unknown"
    if change > 0.5:
        return "strengthening"
    if change < -0.5:
        return "weakening"
    return "flat"


def analyze(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    report = new_report("liquidity_agent", snapshot)
    usd_index = read_metric(snapshot, "data.liquidity.usd_broad_index")
    if usd_index.missing:
        usd_index = read_metric(snapshot, "data.liquidity.dxy")
    fed_bs = read_metric(snapshot, "data.liquidity.fed_balance_sheet")
    rrp = read_metric(snapshot, "data.liquidity.reverse_repo")
    tga = read_metric(snapshot, "data.liquidity.treasury_general_account")
    m2 = read_metric(snapshot, "data.liquidity.m2")
    for metric in (usd_index, fed_bs, rrp, tga, m2):
        add_observation(report, metric)

    fed_hist = liquidity_history(snapshot, "fed_balance_sheet")
    usd_hist = liquidity_history(snapshot, "usd_broad_index")
    if not usd_hist:
        usd_hist = liquidity_history(snapshot, "dxy")
    rrp_hist = liquidity_history(snapshot, "reverse_repo")
    tga_hist = liquidity_history(snapshot, "treasury_general_account")
    m2_hist = liquidity_history(snapshot, "m2")

    score = 0.0
    components: dict[str, float | None] = {}
    fed_change = recent_change(fed_hist, LOOKBACK) if fed_hist else None
    usd_change = recent_change(usd_hist, LOOKBACK) if usd_hist else None
    rrp_change = recent_change(rrp_hist, LOOKBACK) if rrp_hist else None
    tga_change = recent_change(tga_hist, LOOKBACK) if tga_hist else None
    m2_change = recent_change(m2_hist, LOOKBACK) if m2_hist else None

    if fed_change is not None:
        score += 0.35 * _clamp(fed_change / 5.0)
    if usd_change is not None:
        score -= 0.25 * _clamp(usd_change / 3.0)
    if rrp_change is not None:
        score -= 0.15 * _clamp(rrp_change / 10.0)
    if tga_change is not None:
        score -= 0.15 * _clamp(tga_change / 10.0)
    if m2_change is not None:
        score += 0.10 * _clamp(m2_change / 2.0)
    score = _clamp(score)

    components.update(
        {
            "fed_balance_sheet_change_pct": None if fed_change is None else round(fed_change, 2),
            "usd_broad_change_pct": None if usd_change is None else round(usd_change, 2),
            "reverse_repo_change_pct": None if rrp_change is None else round(rrp_change, 2),
            "treasury_general_account_change_pct": None if tga_change is None else round(tga_change, 2),
            "m2_change_pct": None if m2_change is None else round(m2_change, 2),
        }
    )

    def _detail(
        indicator: str,
        history: list[float],
        spot,
        weight: float,
        denominator: float,
        positive: str,
        negative: str,
    ) -> dict[str, Any]:
        current = history[-1] if history else spot.number()
        previous = history[-1 - LOOKBACK] if len(history) > LOOKBACK else None
        change_abs = None if current is None or previous is None else round(current - previous, 6)
        change_pct = None if change_abs is None or previous in (None, 0) else round(change_abs / previous * 100.0, 2)
        status = "OK"
        if current is None:
            status = "MISSING_RAW"
        elif previous is None:
            status = "MISSING_HISTORY"
        source = spot.source or ("FRED history" if history else None)
        if source is None:
            status = "MISSING_SOURCE"
        if status == "OK" and spot.observation_date is None:
            status = "INSUFFICIENT_DATA"
        contribution = None if change_pct is None else round(weight * _clamp(change_pct / denominator), 4)
        return {
            "indicator": indicator,
            "current_value": current,
            "previous_value": previous,
            "change_absolute": change_abs,
            "change_pct": change_pct,
            "observation_date": spot.observation_date,
            "source": source,
            "contribution_to_score": contribution,
            "calculation_status": status,
            "assessment": "unknown" if change_pct is None else (positive if change_pct > 0 else negative),
        }

    component_assessment = {
        "central_bank": _detail("fed_balance_sheet", fed_hist, fed_bs, 0.35, 5.0, "expanding (supportive)", "contracting (tightening)"),
        "usd": _detail("usd_broad_index", usd_hist, usd_index, -0.25, 3.0, "tightening (risk-negative)", "easing (risk-positive)"),
        "reverse_repo": _detail("reverse_repo", rrp_hist, rrp, -0.15, 10.0, "draining reserves (tightening)", "releasing cash (supportive)"),
        "treasury_general_account": _detail("treasury_general_account", tga_hist, tga, -0.15, 10.0, "draining reserves (tightening)", "adding reserves (supportive)"),
        "m2": _detail("m2", m2_hist, m2, 0.10, 2.0, "expanding (supportive)", "contracting (tightening)"),
    }
    missing_components = [name for name, item in component_assessment.items() if item["calculation_status"] != "OK"]
    component_issues = {
        name: item["calculation_status"] for name, item in component_assessment.items() if item["calculation_status"] != "OK"
    }

    has_flows = any(value is not None for value in components.values())
    path_completeness = completeness(
        [
            "data.liquidity.dxy",
            "data.liquidity.fed_balance_sheet",
            "data.liquidity.reverse_repo",
            "data.liquidity.treasury_general_account",
        ],
        snapshot,
    )
    report.confidence = round(
        max(
            0.0,
            0.3
            + 0.4 * path_completeness
            + 0.25 * (1.0 if has_flows else 0.0)
            - 0.05 * len(missing_components),
        ),
        2,
    )
    report.data_quality = "verified" if has_flows and path_completeness == 1.0 else "partial"
    if missing_components:
        report.limitations.append(f"missing liquidity components: {', '.join(missing_components)}")
    if rrp_change is not None:
        report.findings.append(
            f"RRP {'rising' if rrp_change > 0 else 'falling'} ({rrp_change:+.1f}%) interpreted as "
            f"{component_assessment['reverse_repo']['assessment']}."
        )
    if tga_change is not None:
        report.findings.append(
            f"TGA {'rising' if tga_change > 0 else 'falling'} ({tga_change:+.1f}%) interpreted as "
            f"{component_assessment['treasury_general_account']['assessment']}."
        )

    if score > 0.15:
        regime = "expanding"
    elif score < -0.15:
        regime = "contracting"
    else:
        regime = "neutral"

    usd_trend = _trend(usd_hist) if usd_hist else "unknown"
    usd_liquidity = DIRECTION_POSITIVE if score > 0.15 else DIRECTION_NEGATIVE if score < -0.15 else DIRECTION_NEUTRAL

    implications = {
        "equities": DIRECTION_POSITIVE if regime == "expanding" else DIRECTION_NEGATIVE if regime == "contracting" else DIRECTION_NEUTRAL,
        "bonds": DIRECTION_NEUTRAL,
        "gold": DIRECTION_POSITIVE if usd_trend == "weakening" else DIRECTION_MIXED,
        "emerging_markets": DIRECTION_NEGATIVE if usd_trend == "strengthening" else DIRECTION_POSITIVE if usd_trend == "weakening" else DIRECTION_NEUTRAL,
    }

    capital_flows = {
        "us": "inflow" if usd_trend == "strengthening" else "outflow" if usd_trend == "weakening" else "neutral",
        "emerging_markets": "outflow" if usd_trend == "strengthening" else "inflow" if usd_trend == "weakening" else "neutral",
    }

    if not has_flows:
        report.limitations.append("no liquidity history supplied; trend assessment is limited")
        report.findings.append("Insufficient liquidity history for a confident regime call.")
    else:
        report.findings.append(
            f"Liquidity regime: {regime}; USD trend: {usd_trend}; composite liquidity score {score:+.2f}."
        )

    add_evidence(
        report,
        "Liquidity regime from composite flows",
        calculation=(
            f"fed={components['fed_balance_sheet_change_pct']}, usd_broad={components['usd_broad_change_pct']}, "
            f"rrp={components['reverse_repo_change_pct']}, tga={components['treasury_general_account_change_pct']} "
            f"-> score={score:+.2f}"
        ),
    )

    report.risks.append("A single liquidity indicator can give a misleading signal; confirm across dimensions.")
    report.watch_indicators.extend(["usd_broad_index", "fed_balance_sheet", "reverse_repo", "treasury_general_account"])

    risk_level = "elevated" if regime == "contracting" else "low" if regime == "expanding" else "moderate"

    report.extra.update(
        {
            "liquidity_regime": regime,
            "usd_liquidity": usd_liquidity,
            "usd_trend": usd_trend,
            "usd_broad_trend": usd_trend,
            "usd_index": {
                "field": "data.liquidity.usd_broad_index",
                "series": "DTWEXBGS",
                "official_name": "Nominal Broad U.S. Dollar Index",
                "is_ice_dxy": False,
                "note": "This is the FRED broad trade-weighted dollar index, not ICE DXY.",
            },
            "banking_liquidity": DIRECTION_NEUTRAL,
            "market_liquidity": "deteriorating" if regime == "contracting" else "improving" if regime == "expanding" else "stable",
            "capital_flows": capital_flows,
            "market_implications": implications,
            "risk_level": risk_level,
            "liquidity_score": round(score, 3),
            "components": components,
            "component_assessment": component_assessment,
            "missing_components": missing_components,
            "component_issues": component_issues,
        }
    )
    return report.to_dict()