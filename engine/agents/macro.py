"""Macro agent: rule-based economic-regime classification."""

from __future__ import annotations

from typing import Any, Mapping

from ..contracts import (
    DIRECTION_NEGATIVE,
    DIRECTION_NEUTRAL,
    DIRECTION_POSITIVE,
    Metric,
    STATUS_COMPLETED,
    STATUS_INSUFFICIENT,
    add_evidence,
    add_observation,
    completeness,
    new_report,
    read_metric,
)

REQUIRED = [
    "data.macro.us_cpi_yoy",
    "data.macro.us_gdp_growth",
    "data.macro.us_unemployment",
    "data.macro.fed_funds_rate",
]


def _growth_regime(gdp: float | None) -> str:
    if gdp is None:
        return "unknown"
    if gdp < 0:
        return "recession"
    if gdp < 2.5:
        return "slowdown"
    return "expansion"


def _inflation_regime(cpi: float | None) -> str:
    if cpi is None:
        return "unknown"
    if cpi >= 4.5:
        return "high"
    if cpi >= 2.5:
        return "moderate"
    return "low"


def _policy_stance(rate: float | None) -> str:
    if rate is None:
        return "unknown"
    if rate >= 4.0:
        return "restrictive"
    if rate >= 2.0:
        return "neutral"
    return "accommodative"


def analyze(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    report = new_report("macro_agent", snapshot)
    gdp = read_metric(snapshot, "data.macro.us_gdp_growth")
    cpi = read_metric(snapshot, "data.macro.us_cpi_yoy")
    unemployment = read_metric(snapshot, "data.macro.us_unemployment")
    fed = read_metric(snapshot, "data.macro.fed_funds_rate")
    core_pce = read_metric(snapshot, "data.macro.us_core_pce_yoy")
    ecb = read_metric(snapshot, "data.macro.ecb_rate")
    boj = read_metric(snapshot, "data.macro.boj_rate")
    for metric in (gdp, cpi, unemployment, fed, core_pce, ecb, boj):
        add_observation(report, metric)

    score = completeness(REQUIRED, snapshot)
    report.data_quality = "verified" if score == 1.0 else "partial"

    gdp_value = gdp.number()
    cpi_value = cpi.number()
    unemployment_value = unemployment.number()
    fed_value = fed.number()

    covered = 1 + int(not ecb.missing) + int(not boj.missing)
    coverage = covered / 4.0
    gdp_check = "unknown" if gdp_value is None else ("implausible" if gdp_value > 6.0 else "ok")
    confidence = 0.4 + 0.55 * score
    if coverage < 1.0:
        confidence = min(confidence, 0.70)
        report.limitations.append(
            f"country coverage incomplete ({covered}/4: US/EU/JP/CN); macro confidence capped at 0.70"
        )
    if gdp_check == "implausible":
        confidence -= 0.15
        report.limitations.append(
            f"US GDP yoy {gdp_value:.2f}% is implausible; verify nominal vs real, annualized vs yoy, "
            "seasonal adjustment and the prior-period base"
        )
    report.confidence = round(max(0.0, min(1.0, confidence)), 2)

    regime = "unknown" if gdp_check == "implausible" else _growth_regime(gdp_value)
    inflation = _inflation_regime(cpi_value)
    policy = _policy_stance(fed_value)
    real_rate = None if fed_value is None or cpi_value is None else fed_value - cpi_value

    implications: dict[str, str] = {
        "equities": DIRECTION_NEUTRAL,
        "bonds": DIRECTION_NEUTRAL,
        "usd": DIRECTION_NEUTRAL,
        "gold": DIRECTION_NEUTRAL,
    }
    if regime == "expansion":
        implications["equities"] = DIRECTION_POSITIVE
        implications["bonds"] = DIRECTION_NEGATIVE
    elif regime == "slowdown":
        implications["equities"] = DIRECTION_NEUTRAL
        implications["bonds"] = DIRECTION_POSITIVE
    elif regime == "recession":
        implications["equities"] = DIRECTION_NEGATIVE
        implications["bonds"] = DIRECTION_POSITIVE
    if inflation == "high":
        implications["bonds"] = DIRECTION_NEGATIVE
        implications["gold"] = DIRECTION_POSITIVE
    if real_rate is not None:
        implications["gold"] = DIRECTION_POSITIVE if real_rate < 0 else DIRECTION_NEGATIVE
        implications["usd"] = DIRECTION_POSITIVE if real_rate > 1 else DIRECTION_NEGATIVE

    if score < 0.5:
        report.status = STATUS_INSUFFICIENT
        report.limitations.append("insufficient macro data for a reliable regime call")

    us_outlook = {
        "expansion": "constructive",
        "slowdown": "cautious",
        "recession": "defensive",
        "unknown": "uncertain",
    }[regime]
    outlook = us_outlook if coverage >= 1.0 else "uncertain"

    macro_score = {
        "expansion": 0.6,
        "slowdown": -0.1,
        "recession": -0.8,
        "unknown": 0.0,
    }[regime]
    if inflation == "high":
        macro_score -= 0.1

    report.findings.append(
        f"US growth regime: {regime}; inflation: {inflation}; policy: {policy}."
    )
    if gdp_check == "implausible":
        report.findings.append("GDP is flagged implausible and excluded from the regime score; regime is provisional.")
    if unemployment_value is not None:
        report.findings.append(f"US unemployment at {unemployment_value:.1f}%.")
    if real_rate is not None:
        report.findings.append(f"Approximate ex-post real policy rate (headline CPI): {real_rate:.2f}%.")
        report.limitations.append(
            "real policy rate is approximate and ex-post; expected real rate and TIPS real yield are distinct"
        )
    if not core_pce.missing:
        report.findings.append(f"US core PCE yoy: {core_pce.number():.2f}%.")

    add_evidence(report, "Growth regime derived from GDP growth", gdp, calculation=f"gdp={gdp_value} -> {regime}")
    add_evidence(report, "Inflation regime derived from CPI", cpi, calculation=f"cpi={cpi_value} -> {inflation}")

    report.risks.extend(
        [
            "Sticky inflation could keep policy restrictive.",
            "Revisions to GDP or CPI may change the regime classification.",
        ]
    )
    report.watch_indicators.extend(["us_cpi_yoy", "us_gdp_growth", "fed_funds_rate", "us_unemployment"])

    report.extra.update(
        {
            "economic_regime": regime,
            "regime_provisional": gdp_check == "implausible",
            "us_outlook": us_outlook,
            "global_outlook": outlook,
            "country_coverage": round(coverage, 2),
            "gdp_check": gdp_check,
            "core_pce_yoy": None if core_pce.missing else core_pce.number(),
            "countries": {
                "US": {
                    "growth": regime,
                    "inflation": inflation,
                    "monetary_policy": policy,
                    "unemployment": unemployment_value,
                    "real_policy_rate": None if real_rate is None else round(real_rate, 2),
                    "real_policy_rate_approx": True,
                }
            },
            "market_implications": implications,
            "key_risks": list(report.risks),
            "macro_score": round(macro_score, 3),
        }
    )
    return report.to_dict()