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
    parse_datetime,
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
    reference = parse_datetime(snapshot.get("timestamp"))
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
        reference=None,
        stale_days: float = 5.0,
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
        observed = parse_datetime(spot.observation_date)
        age_days = None if observed is None or reference is None else round((reference - observed).total_seconds() / 86400.0, 1)
        is_stale = age_days is not None and age_days > stale_days
        if status == "OK" and spot.observation_date is None:
            status = "INSUFFICIENT_DATA"
        if status == "OK" and is_stale:
            status = "STALE"
        eligible = (
            status == "OK"
            and current is not None
            and previous is not None
            and spot.observation_date is not None
            and source is not None
        )
        contribution = round(weight * _clamp(change_pct / denominator), 4) if eligible and change_pct is not None else None
        materiality = "unknown"
        if change_abs is not None:
            if indicator == "reverse_repo":
                magnitude = abs(change_abs)
                materiality = "low" if magnitude < 50 else "medium" if magnitude < 200 else "high"
            elif indicator in ("treasury_general_account", "central_bank"):
                magnitude = abs(change_abs)
                materiality = "low" if magnitude < 1e5 else "medium" if magnitude < 5e5 else "high"
            elif indicator == "m2":
                magnitude = abs(change_abs)
                materiality = "low" if magnitude < 100 else "medium" if magnitude < 500 else "high"
            elif change_pct is not None:
                materiality = "low" if abs(change_pct) < 0.5 else "medium" if abs(change_pct) < 2 else "high"
        return {
            "indicator": indicator,
            "current_value": current,
            "previous_value": previous,
            "change_absolute": change_abs,
            "change_pct": change_pct,
            "observation_date": spot.observation_date,
            "source": source,
            "age_days": age_days,
            "is_stale": is_stale,
            "eligible": eligible,
            "weight": abs(weight),
            "scale_materiality": materiality,
            "contribution_to_score": contribution,
            "calculation_status": status,
            "assessment": "unknown" if change_pct is None else (positive if change_pct > 0 else negative),
        }

    component_assessment = {
        "central_bank": _detail("fed_balance_sheet", fed_hist, fed_bs, 0.35, 5.0, "expanding (supportive)", "contracting (tightening)", reference, 14),
        "usd": _detail("usd_broad_index", usd_hist, usd_index, -0.25, 3.0, "tightening (risk-negative)", "easing (risk-positive)", reference, 5),
        "reverse_repo": _detail("reverse_repo", rrp_hist, rrp, -0.15, 10.0, "draining reserves (tightening)", "releasing cash (supportive)", reference, 5),
        "treasury_general_account": _detail("treasury_general_account", tga_hist, tga, -0.15, 10.0, "draining reserves (tightening)", "adding reserves (supportive)", reference, 14),
        "m2": _detail("m2", m2_hist, m2, 0.10, 2.0, "expanding (supportive)", "contracting (tightening)", reference, 60),
    }
    missing_components = [name for name, item in component_assessment.items() if item["calculation_status"] != "OK"]
    component_issues = {
        name: item["calculation_status"] for name, item in component_assessment.items() if item["calculation_status"] != "OK"
    }
    eligible_components = [name for name, item in component_assessment.items() if item["eligible"]]
    coverage = sum(item["weight"] for item in component_assessment.values() if item["eligible"])
    if len(eligible_components) < 3 or coverage < 0.5:
        score = None
        calculation_status = "INSUFFICIENT_DATA"
    else:
        score = _clamp(sum(item["contribution_to_score"] or 0.0 for item in component_assessment.values()))
        calculation_status = "OK"
    if calculation_status == "OK" and missing_components:
        calculation_status = "PARTIAL_VALID"
    if calculation_status == "OK":
        liquidity_eligibility = "ELIGIBLE"
    elif calculation_status == "PARTIAL_VALID":
        liquidity_eligibility = "CONDITIONAL"
    else:
        liquidity_eligibility = "BLOCKED"
    if calculation_status == "INSUFFICIENT_DATA":
        report.status = "insufficient_data"
        report.limitations.append(
            "liquidity score not computed: fewer than 3 eligible components or coverage below 50%"
        )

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
    confidence = (
        0.3
        + 0.4 * path_completeness
        + 0.25 * (1.0 if has_flows else 0.0)
        - 0.05 * len(missing_components)
    )
    if calculation_status == "INSUFFICIENT_DATA":
        confidence = min(confidence, 0.20)
    report.confidence = round(max(0.0, confidence), 2)
    report.data_quality = "verified" if has_flows and path_completeness == 1.0 else "partial"
    if missing_components:
        report.limitations.append(f"missing liquidity components: {', '.join(missing_components)}")
    if rrp_change is not None:
        report.findings.append(
            f"RRP {'rising' if rrp_change > 0 else 'falling'} ({rrp_change:+.1f}%) interpreted as "
            f"{component_assessment['reverse_repo']['assessment']}."
        )
        if component_assessment["reverse_repo"].get("scale_materiality") == "low":
            report.findings.append(
                "RRP absolute balance is small; the percentage move alone overstates the liquidity impact."
            )
    if tga_change is not None:
        report.findings.append(
            f"TGA {'rising' if tga_change > 0 else 'falling'} ({tga_change:+.1f}%) interpreted as "
            f"{component_assessment['treasury_general_account']['assessment']}."
        )

    score_value = 0.0 if score is None else score
    score_text = "n/a" if score is None else f"{score:+.2f}"
    if score is None:
        regime = "unknown"
    elif score > 0.15:
        regime = "expanding"
    elif score < -0.15:
        regime = "contracting"
    else:
        regime = "neutral"

    usd_trend = _trend(usd_hist) if usd_hist else "unknown"
    usd_liquidity = DIRECTION_POSITIVE if score is not None and score > 0.15 else DIRECTION_NEGATIVE if score is not None and score < -0.15 else DIRECTION_NEUTRAL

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
            f"Liquidity regime: {regime}; USD trend: {usd_trend}; composite liquidity score {"n/a" if score is None else f"{score:+.2f}"}; "
            f"calculation {calculation_status}; eligibility {liquidity_eligibility}."
        )

    add_evidence(
        report,
        "Liquidity regime from composite flows",
        calculation=(
            f"fed={components['fed_balance_sheet_change_pct']}, usd_broad={components['usd_broad_change_pct']}, "
            f"rrp={components['reverse_repo_change_pct']}, tga={components['treasury_general_account_change_pct']} "
            f"-> score={score_text}"
        ),
    )

    report.risks.append("A single liquidity indicator can give a misleading signal; confirm across dimensions.")
    report.watch_indicators.extend(["usd_broad_index", "fed_balance_sheet", "reverse_repo", "treasury_general_account"])

    risk_level = "unknown" if regime == "unknown" else "elevated" if regime == "contracting" else "low" if regime == "expanding" else "moderate"

    report.extra.update(
        {
            "liquidity_regime": regime,
            "liquidity_calculation_status": calculation_status,
            "liquidity_eligibility": liquidity_eligibility,
            "eligible_components": eligible_components,
            "coverage": round(coverage, 3),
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
            "liquidity_score": None if score is None else round(score, 3),
            "components": components,
            "component_assessment": component_assessment,
            "missing_components": missing_components,
            "component_issues": component_issues,
        }
    )
    return report.to_dict()