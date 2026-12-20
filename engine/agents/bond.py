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


def analyze(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    report = new_report("bond_agent", snapshot)
    y2 = read_metric(snapshot, "data.bonds.us_2y_yield")
    y10 = read_metric(snapshot, "data.bonds.us_10y_yield")
    y30 = read_metric(snapshot, "data.bonds.us_30y_yield")
    cpi = read_metric(snapshot, "data.macro.us_cpi_yoy")
    fed = read_metric(snapshot, "data.macro.fed_funds_rate")
    credit_spread = read_metric(snapshot, "data.bonds.credit_spread")
    for metric in (y2, y10, y30, credit_spread):
        add_observation(report, metric)

    score = completeness(
        ["data.bonds.us_2y_yield", "data.bonds.us_10y_yield", "data.bonds.us_30y_yield"], snapshot
    )
    report.confidence = round(0.35 + 0.55 * score, 2)
    report.data_quality = "verified" if score == 1.0 else "partial"

    two = y2.number()
    ten = y10.number()
    thirty = y30.number()
    spread = None if two is None or ten is None else round(ten - two, 3)
    shape = _curve_shape(spread)

    ten_hist = bond_history(snapshot, "us_10y_yield")
    ten_change = recent_change(ten_hist, LOOKBACK) if ten_hist else None
    if ten_change is None:
        direction = "unknown"
    elif ten_change > 0.05:
        direction = "rising"
    elif ten_change < -0.05:
        direction = "falling"
    else:
        direction = "stable"

    real_yield = None
    if ten is not None and cpi.number() is not None:
        real_yield = round(ten - cpi.number(), 3)
    real_direction = "unknown" if real_yield is None else ("rising" if real_yield > 1.5 else "falling" if real_yield < 0 else "stable")

    inflation_expectations = DIRECTION_NEGATIVE if (cpi.number() or 0) > 3.0 else DIRECTION_NEUTRAL

    credit = "unknown"
    if credit_spread.number() is not None:
        credit = "deteriorating" if credit_spread.number() > 4.0 else "stable"

    if direction == "rising":
        duration_outlook = "cautious"
        bond_score = -0.3
    elif direction == "falling":
        duration_outlook = "favorable"
        bond_score = 0.4
    else:
        duration_outlook = "neutral"
        bond_score = 0.0
    if shape == "inverted":
        bond_score -= 0.2
    if credit == "deteriorating":
        bond_score -= 0.2

    cross_asset = {
        "equities": DIRECTION_NEGATIVE if direction == "rising" else DIRECTION_POSITIVE if direction == "falling" else DIRECTION_NEUTRAL,
        "gold": DIRECTION_POSITIVE if real_yield is not None and real_yield < 0 else DIRECTION_NEGATIVE if real_yield is not None and real_yield > 1.5 else DIRECTION_MIXED,
        "usd": DIRECTION_POSITIVE if (fed.number() or 0) > (cpi.number() or 0) else DIRECTION_NEGATIVE,
    }

    report.findings.append(
        f"10Y-2Y spread {spread} ({shape}); 10Y direction {direction}; real yield {real_yield}."
    )
    if credit_spread.number() is not None:
        report.findings.append(f"Credit spread at {credit_spread.number():.2f}%.")
    if spread is not None and shape == "inverted":
        report.risks.append("Inverted curve signals elevated recession risk.")
    if direction == "rising":
        report.risks.append("Rising yields pressure equity valuations and long-duration bonds.")

    add_evidence(report, "Curve spread = 10Y - 2Y", calculation=f"{ten} - {two} = {spread} ({shape})")
    add_evidence(report, "Price sensitivity: %dP/P ~ -modified_duration * dy", calculation="ignore convexity for small parallel shifts")

    report.watch_indicators.extend(["us_10y_yield", "us_2y_yield", "credit_spread"])

    report.extra.update(
        {
            "yield_curve": {"shape": shape, "10y_2y_spread": spread, "direction": direction},
            "real_yields": real_direction,
            "inflation_expectations": inflation_expectations,
            "credit_conditions": credit,
            "duration_outlook": duration_outlook,
            "bond_opportunities": [],
            "cross_asset_implications": cross_asset,
            "bond_score": round(bond_score, 3),
            "rates": {"2y": two, "10y": ten, "30y": thirty, "real_10y": real_yield},
        }
    )
    return report.to_dict()