"""Bond agent: yield-curve, real-yield and credit assessment."""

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
from ._helpers import bond_history, recent_change

LOOKBACK = 20


def _curve_shape(spread: float | None) -> str:
    if spread is None:
        return "unknown"
    if spread < -0.1:
        return "inverted"
    if spread < 0.4:
        return "flat"
    return "steep"


def _percentile_rank(values: list[float], value: float | None) -> float | None:
    if value is None or not values:
        return None
    below = sum(1 for item in values if item <= value)
    return round(below / len(values) * 100.0, 1)


def analyze(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    report = new_report("bond_agent", snapshot)
    y2 = read_metric(snapshot, "data.bonds.us_2y_yield")
    y3m = read_metric(snapshot, "data.bonds.us_3m_yield")
    y10 = read_metric(snapshot, "data.bonds.us_10y_yield")
    y30 = read_metric(snapshot, "data.bonds.us_30y_yield")
    tips = read_metric(snapshot, "data.bonds.tips_10y")
    cpi = read_metric(snapshot, "data.macro.us_cpi_yoy")
    be5 = read_metric(snapshot, "data.bonds.breakeven_5y")
    be10 = read_metric(snapshot, "data.bonds.breakeven_10y")
    hy = read_metric(snapshot, "data.bonds.credit_spread")
    if hy.missing:
        hy = read_metric(snapshot, "data.bonds.credit_spread_hy")
    ig = read_metric(snapshot, "data.bonds.credit_spread_ig")
    fed = read_metric(snapshot, "data.macro.fed_funds_rate")
    for metric in (y2, y3m, y10, y30, tips, be5, be10, hy, ig):
        add_observation(report, metric)

    score = completeness(["data.bonds.us_2y_yield", "data.bonds.us_10y_yield", "data.bonds.us_30y_yield"], snapshot)
    report.data_quality = "verified" if score == 1.0 else "partial"

    two = y2.number()
    three_m = y3m.number()
    ten = y10.number()
    thirty = y30.number()
    spread = None if two is None or ten is None else round(ten - two, 3)
    spread_3m = None if three_m is None or ten is None else round(ten - three_m, 3)
    shape = _curve_shape(spread)

    ten_hist = bond_history(snapshot, "us_10y_yield")
    two_hist = bond_history(snapshot, "us_2y_yield")
    ten_change = recent_change(ten_hist, LOOKBACK) if ten_hist else None
    if ten_change is None:
        direction = "unknown"
    elif ten_change > 0.05:
        direction = "rising"
    elif ten_change < -0.05:
        direction = "falling"
    else:
        direction = "stable"

    spread_hist = [b - a for a, b in zip(two_hist, ten_hist)] if two_hist and ten_hist else []
    spread_percentile = _percentile_rank(spread_hist, spread_hist[-1]) if spread_hist else None
    prior_spread = round(spread_hist[0], 3) if spread_hist else None
    prior_ten = ten_hist[0] if ten_hist else None
    prior_two = two_hist[0] if two_hist else None
    comparison_days = max(0, len(spread_hist) - 1)
    spread_change = None
    if spread is not None and prior_spread is not None:
        spread_change = round(spread - prior_spread, 3)
    slope = "unknown"
    if spread_change is not None:
        slope = "steepening" if spread_change > 0.02 else "flattening" if spread_change < -0.02 else "stable"
    two_change = recent_change(two_hist, len(two_hist) - 1) if len(two_hist) > 1 else None
    ten_change = recent_change(ten_hist, len(ten_hist) - 1) if len(ten_hist) > 1 else None
    if two_change is not None and ten_change is not None:
        if two_change < -0.01 and ten_change < -0.01:
            driver = "bull"
            movement_classification = "VERIFIED"
        elif two_change > 0.01 and ten_change > 0.01:
            driver = "bear"
            movement_classification = "VERIFIED"
        else:
            driver = "mixed"
            movement_classification = "VERIFIED"
    else:
        driver = "bull" if direction == "falling" else "bear" if direction == "rising" else "neutral"
        movement_classification = "UNVERIFIED"
    movement = f"{driver}_{slope}"

    real_yield = None
    real_source = "unknown"
    if not tips.missing:
        real_yield = tips.number()
        real_source = "10Y TIPS (DFII10)"
    elif ten is not None and cpi.number() is not None:
        real_yield = round(ten - cpi.number(), 3)
        real_source = "approximate 10Y minus headline CPI"
    real_direction = "unknown" if real_yield is None else ("high" if real_yield > 2.0 else "low" if real_yield < 0 else "moderate")

    be10_value = be10.number()
    if be10_value is None:
        inflation_expectations = "unknown"
    elif be10_value >= 2.5:
        inflation_expectations = "high"
    elif be10_value <= 2.0:
        inflation_expectations = "low"
    else:
        inflation_expectations = "stable"

    credit = "unknown"
    if hy.number() is not None:
        credit = "deteriorating" if hy.number() > 4.5 else "tight" if hy.number() < 3.0 else "stable"

    if direction == "falling" and real_yield is not None and real_yield < 2.0 and inflation_expectations != "high":
        duration_outlook = "favorable"
        bond_score = 0.2
    elif direction == "rising" or (real_yield is not None and real_yield > 2.5):
        duration_outlook = "cautious"
        bond_score = -0.2
    else:
        duration_outlook = "neutral"
        bond_score = 0.0
    if shape == "inverted":
        bond_score -= 0.1
    if credit == "deteriorating":
        bond_score -= 0.2
    if be10.missing or tips.missing:
        report.limitations.append("breakeven or TIPS series unavailable; term premium/MOVE/convexity not supplied")
    confidence = 0.30 + 0.35 * score + (0.20 if spread_hist else 0.0) + (0.15 if not be10.missing and not tips.missing else 0.0)
    if movement_classification == "UNVERIFIED":
        confidence -= 0.10
    if credit == "unknown":
        confidence -= 0.05
    confidence = min(confidence, 0.90)
    report.confidence = round(max(0.0, min(1.0, confidence)), 2)
    report.extra["confidence_basis"] = [
        f"curve coverage {score:.0%}",
        "history available" if spread_hist else "no curve history",
        "breakeven+TIPS available" if not be10.missing and not tips.missing else "breakeven/TIPS incomplete",
    ]

    cross_asset = {
        "equities": DIRECTION_NEGATIVE if direction == "rising" else DIRECTION_POSITIVE if direction == "falling" else DIRECTION_NEUTRAL,
        "gold": DIRECTION_POSITIVE if real_yield is not None and real_yield < 0 else DIRECTION_NEGATIVE if real_yield is not None and real_yield > 1.5 else DIRECTION_MIXED,
        "usd": DIRECTION_POSITIVE if (fed.number() or 0) > (cpi.number() or 0) else DIRECTION_NEGATIVE,
    }

    report.findings.append(
        f"10Y-2Y {spread} ({shape}, {movement}, percentile {spread_percentile}); 10Y-3M {spread_3m}; "
        f"10Y {direction}; real yield {real_yield} ({real_source}); breakeven10 {be10_value}."
    )
    if hy.number() is not None:
        report.findings.append(
            f"Credit: HY OAS {hy.number():.2f}% ({credit}), IG OAS {None if ig.missing else ig.number()}%."
        )
    if shape == "inverted":
        report.risks.append("Inverted curve signals elevated recession risk.")
    if direction == "rising":
        report.risks.append("Rising yields pressure equity valuations and long-duration bonds.")
    if credit == "deteriorating":
        report.risks.append("High-yield credit spreads are widening.")

    add_evidence(report, "Curve spread = 10Y - 2Y", calculation=f"{ten} - {two} = {spread} ({shape})")
    add_evidence(report, "Price sensitivity: %dP/P ~ -modified_duration * dy", calculation="ignore convexity for small parallel shifts")

    report.watch_indicators.extend(["us_10y_yield", "us_2y_yield", "us_3m_yield", "credit_spread_hy", "breakeven_10y"])

    report.extra.update(
        {
            "yield_curve": {
                "shape": shape,
                "current_10y_2y_spread_pct": spread,
                "prior_10y_2y_spread_pct": prior_spread,
                "10y_2y_spread": spread,
                "10y_3m_spread": spread_3m,
                "comparison_days": comparison_days,
                "spread_change_bps": None if spread_change is None else round(spread_change * 100, 1),
                "current_10y_yield": ten,
                "prior_10y_yield": prior_ten,
                "current_2y_yield": two,
                "prior_2y_yield": prior_two,
                "direction": direction,
                "percentile": spread_percentile,
                "slope_movement": slope,
                "movement": movement,
                "movement_classification": movement_classification,
            },
            "real_yields": {"level": real_yield, "assessment": real_direction, "source": real_source},
            "inflation_expectations": {"assessment": inflation_expectations, "breakeven_10y": be10_value, "breakeven_5y": None if be5.missing else be5.number()},
            "credit": {
                "conditions": credit,
                "hy_spread": None if hy.missing else hy.number(),
                "ig_spread": None if ig.missing else ig.number(),
                "definition": "HY OAS (FRED BAMLH0A0HYM2); IG OAS (FRED BAMLC0A0CM)",
            },
            "credit_conditions": credit,
            "duration_outlook": duration_outlook,
            "bond_opportunities": [],
            "cross_asset_implications": cross_asset,
            "bond_score": round(bond_score, 3),
            "rates": {"3m": three_m, "2y": two, "10y": ten, "30y": thirty, "real_10y": real_yield},
        }
    )
    return report.to_dict()
