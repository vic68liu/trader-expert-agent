"""Investment Decision Engine v2: gates, five dimensions, evidence-based conflicts.

Risk and the Auditor are independent gates, not directional scores. Missing
dimensions are excluded (and renormalized) rather than treated as neutral, and a
bullish candidate is capped when evidence, strategy validity or risk is missing.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..config import EngineConfig
from ..contracts import to_iso
from ..validation import ValidationResult

STRONG_BUY = "STRONG_BUY"
BUY = "BUY"
HOLD = "HOLD"
WAIT = "WAIT"
SELL = "SELL"
STRONG_SELL = "STRONG_SELL"
REJECT = "REJECT"
INSUFFICIENT = "INSUFFICIENT_DATA"

AGENTS = ["macro", "liquidity", "bond", "equity", "technical", "risk", "auditor"]
DIMENSIONS = ("macro", "liquidity", "bond", "equity", "technical")

CONFLICT_TEMPLATES: dict[frozenset[str], dict[str, str]] = {
    frozenset({"macro", "liquidity"}): {
        "issue": "Growth is constructive while liquidity is contracting",
        "causal": "Tighter liquidity can offset growth by raising funding costs and compressing valuations.",
        "conditions_a": "liquidity stabilizes; earnings can absorb higher funding costs",
        "conditions_b": "earnings revisions weaken; credit spreads widen",
        "resolution": "Require liquidity stabilization or evidence that earnings can absorb tighter funding before adding exposure.",
        "unresolved": "Funding-cost pass-through to earnings is not directly observed.",
    },
    frozenset({"macro", "technical"}): {
        "issue": "The economic horizon and the price-trend horizon disagree",
        "causal": "Macro transmission to prices lags, so the trend may already price the macro view or vice versa.",
        "conditions_a": "price reclaims MA20 and then MA50 on volume",
        "conditions_b": "macro data deteriorates further while price stays below MA50",
        "resolution": "Treat the horizons separately; require technical confirmation before entry.",
        "unresolved": "The horizon mismatch cannot be resolved with a single snapshot.",
    },
    frozenset({"liquidity", "equity"}): {
        "issue": "Fundamentals are positive while liquidity is contracting",
        "causal": "Higher funding costs can compress multiples and earnings even when fundamentals look sound.",
        "conditions_a": "fundamentals withstand a higher discount rate; liquidity stabilizes",
        "conditions_b": "credit spreads widen; earnings revisions fall",
        "resolution": "Confirm that fundamentals can withstand tighter financial conditions before adding exposure.",
        "unresolved": "Sensitivity of earnings to funding costs is not measured.",
    },
    frozenset({"liquidity", "technical"}): {
        "issue": "Liquidity is a headwind while the price trend is constructive",
        "causal": "Liquidity shocks often hit prices with a lag; the trend may not yet reflect tighter conditions.",
        "conditions_a": "liquidity stabilizes; the trend holds above MA50",
        "conditions_b": "liquidity deteriorates and price loses MA50",
        "resolution": "Prefer entries after both liquidity and price structure stop deteriorating.",
        "unresolved": "Timing of liquidity transmission is uncertain.",
    },
    frozenset({"equity", "technical"}): {
        "issue": "The asset may be attractive but entry timing is poor",
        "causal": "Valuation and price trend operate on different horizons; cheap assets can keep falling.",
        "conditions_a": "price reclaims MA20/MA50 with volume",
        "conditions_b": "valuation remains unattractive after the trend reversal",
        "resolution": "Separate attractiveness from timing; wait for technical confirmation.",
        "unresolved": "No evidence that the current price fully reflects fundamentals.",
    },
}


def _number(report: Mapping[str, Any] | None, field: str, statuses: tuple[str, ...] = ("completed", "partial")) -> float | None:
    if not isinstance(report, Mapping):
        return None
    if report.get("status", "completed") not in statuses:
        return None
    if field == "technical_score" and report.get("diagnostic_only"):
        return None
    value = report.get(field)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _classify(score: float, thresholds: Mapping[str, float]) -> str:
    if score >= thresholds["strong_buy"]:
        return STRONG_BUY
    if score >= thresholds["buy"]:
        return BUY
    if score <= thresholds["strong_sell"]:
        return STRONG_SELL
    if score <= thresholds["sell"]:
        return SELL
    return HOLD


def _risk_gate(reports: Mapping[str, Mapping[str, Any]]) -> str:
    decision = (reports.get("risk") or {}).get("risk_decision")
    if decision == "REJECTED":
        return "BLOCKED"
    if decision == "APPROVED_WITH_RESTRICTIONS":
        return "RESTRICTED"
    if decision == "INSUFFICIENT_DATA" or decision is None:
        return "INSUFFICIENT_DATA"
    return "PASS"


def _audit_gate(reports: Mapping[str, Mapping[str, Any]]) -> str:
    return str((reports.get("auditor") or {}).get("audit_result") or "INSUFFICIENT_DATA")


def _market_regime(reports: Mapping[str, Mapping[str, Any]]) -> str:
    macro_regime = (reports.get("macro") or {}).get("economic_regime")
    liquidity_regime = (reports.get("liquidity") or {}).get("liquidity_regime")
    if macro_regime == "recession":
        return "risk_off"
    if macro_regime == "expansion" and liquidity_regime == "expanding":
        return "risk_on"
    if macro_regime == "expansion":
        return "neutral"
    if liquidity_regime == "contracting":
        return "cautious"
    return "cautious"


def _evidence(report: Mapping[str, Any], limit: int = 3) -> list[str]:
    items: list[str] = []
    for entry in (report.get("evidence") or [])[:limit]:
        if isinstance(entry, Mapping) and entry.get("claim"):
            items.append(str(entry["claim"]))
    for finding in (report.get("findings") or [])[:limit]:
        if len(items) >= limit:
            break
        items.append(str(finding))
    return items[:limit]


def _conflicts(scores: Mapping[str, float | None], reports: Mapping[str, Mapping[str, Any]], candidate: str) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    names = [name for name in DIMENSIONS if scores.get(name) is not None]
    for index, first in enumerate(names):
        for second in names[index + 1 :]:
            a = float(scores[first])  # type: ignore[arg-type]
            b = float(scores[second])  # type: ignore[arg-type]
            if not ((a >= 0.15 and b <= -0.15) or (a <= -0.15 and b >= 0.15)):
                continue
            positive, negative = (first, second) if a >= 0.15 else (second, first)
            template = CONFLICT_TEMPLATES.get(frozenset({first, second}), {})
            impact = "WAIT" if candidate in (BUY, STRONG_BUY) else "monitor"
            conflicts.append(
                {
                    "conflict_id": f"C{len(conflicts) + 1:03d}",
                    "agents": [positive, negative],
                    "conflict": template.get("issue", f"{positive} is positive while {negative} is negative"),
                    "issue": template.get("issue", f"{positive} is positive while {negative} is negative"),
                    "evidence_for_side_a": _evidence(reports.get(positive) or {}),
                    "evidence_for_side_b": _evidence(reports.get(negative) or {}),
                    "different_time_horizons": frozenset({first, second}) in (
                        frozenset({"macro", "technical"}),
                        frozenset({"equity", "technical"}),
                    ),
                    "causal_analysis": template.get("causal", "The two dimensions may respond to different drivers and horizons."),
                    "conditions_for_side_a": [template.get("conditions_a", f"{positive} evidence strengthens")],
                    "conditions_for_side_b": [template.get("conditions_b", f"{negative} evidence strengthens")],
                    "resolution": template.get(
                        "resolution",
                        f"Require {negative} to stabilize before acting on {positive}; preserve the disagreement.",
                    ),
                    "unresolved_uncertainty": template.get("unresolved", "The evidence does not identify which side will dominate."),
                    "decision_impact": impact,
                }
            )
    return conflicts


def _scenarios(reports: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    macro = reports.get("macro") or {}
    liquidity = reports.get("liquidity") or {}
    technical = reports.get("technical") or {}
    return {
        "bull": {
            "triggering_conditions": [
                "liquidity stabilizes or expands",
                "Treasury yields stop rising",
                f"{technical.get('ticker', 'the market')} confirms a breakout on volume",
            ],
            "expected_market_behavior": "Risk appetite improves and equities trend higher.",
            "beneficiaries": ["equities", "cyclical sectors", "commodities"],
            "losers": ["long-duration bonds if yields rise", "defensive assets"],
            "invalidation": ["liquidity deteriorates again", "breakout fails"],
        },
        "base": {
            "triggering_conditions": [
                f"macro regime remains {macro.get('economic_regime', 'unknown')}",
                f"liquidity remains {liquidity.get('liquidity_regime', 'unknown')}",
            ],
            "expected_market_behavior": "Range-bound markets with selective opportunities.",
            "beneficiaries": ["quality assets", "cash-like instruments"],
            "losers": ["high-valuation, low-quality assets"],
            "invalidation": ["a regime change in growth or liquidity"],
        },
        "bear": {
            "triggering_conditions": ["growth deteriorates", "credit spreads widen", "risk limits are breached"],
            "expected_market_behavior": "Equities decline and volatility rises; capital preservation dominates.",
            "beneficiaries": ["government bonds", "USD", "gold"],
            "losers": ["equities", "credit", "leveraged positions"],
            "invalidation": ["policy easing restores liquidity and growth"],
        },
    }


def _opportunities(reports: Mapping[str, Mapping[str, Any]], decision: str) -> list[dict[str, Any]]:
    if decision not in (BUY, STRONG_BUY):
        return []
    equity = reports.get("equity") or {}
    technical = reports.get("technical") or {}
    technical_by_ticker = {asset["ticker"]: asset for asset in technical.get("assets", []) if isinstance(asset, Mapping)}
    opportunities: list[dict[str, Any]] = []
    for asset in equity.get("assets", []):
        if not isinstance(asset, Mapping) or asset.get("investment_outlook") != "positive":
            continue
        ticker = asset.get("ticker")
        tech = technical_by_ticker.get(ticker, {})
        opportunities.append(
            {
                "asset": ticker,
                "ticker": ticker,
                "direction": BUY,
                "horizon": "medium_term",
                "entry_conditions": list(tech.get("entry_conditions", [])) or ["wait for technical confirmation"],
                "reference_price": tech.get("price"),
                "reference_timestamp": None,
                "target": None,
                "exit_conditions": list(tech.get("exit_conditions", [])),
                "stop_loss": None,
                "invalidation": list(tech.get("exit_conditions", [])),
                "risk_reward": None,
                "max_position_size": None,
                "supporting_evidence": [
                    f"valuation={asset.get('valuation')}",
                    f"quality={asset.get('fundamental_quality')}",
                    f"growth={asset.get('growth')}",
                ],
                "counterarguments": list(asset.get("risks", [])),
            }
        )
    return opportunities


def _assessments(reports: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    fields = {
        "macro": ("economic_regime", "macro_score"),
        "liquidity": ("liquidity_regime", "liquidity_score"),
        "bond": ("duration_outlook", "bond_score"),
        "equity": ("market_outlook", "fundamental_score"),
        "technical": ("trend", "technical_score"),
        "risk": ("risk_decision", "risk_score"),
        "auditor": ("audit_result", None),
    }
    result: dict[str, Any] = {}
    for agent in AGENTS:
        report = reports.get(agent) or {}
        field, score_field = fields[agent]
        summary = report.get(field)
        status = report.get("status", "unavailable")
        if agent == "risk":
            analysis_status = "insufficient_data" if report.get("risk_decision") == "INSUFFICIENT_DATA" else "complete"
        elif agent == "auditor":
            audit_value = report.get("audit_result")
            analysis_status = "failed" if audit_value == "FAIL" else "research_only" if audit_value in ("CONDITIONAL_PASS", "INSUFFICIENT_DATA") else "complete"
        else:
            analysis_status = "insufficient_data" if status == "insufficient_data" else "complete"
        entry: dict[str, Any] = {
            "status": status,
            "analysis_status": analysis_status,
            "summary": summary if not isinstance(summary, Mapping) else summary.get("daily"),
            "confidence": report.get("confidence"),
        }
        if score_field:
            entry["score"] = report.get(score_field)
        result[agent] = entry
    return result


def run_decision(
    reports: Mapping[str, Mapping[str, Any]],
    validation: ValidationResult,
    config: EngineConfig | None = None,
    proposed_trade: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    config = config or EngineConfig()
    base_weights = config.normalized_weights()
    thresholds = config.thresholds

    scores: dict[str, float | None] = {
        "macro": _number(reports.get("macro"), "macro_score"),
        "liquidity": _number(reports.get("liquidity"), "liquidity_score"),
        "bond": _number(reports.get("bond"), "bond_score"),
        "equity": _number(reports.get("equity"), "fundamental_score"),
        "technical": _number(reports.get("technical"), "technical_score"),
    }
    available = {name: value for name, value in scores.items() if value is not None}
    total_weight = sum(base_weights.get(name, 0.0) for name in available)
    effective_weights = {
        name: (base_weights.get(name, 0.0) / total_weight if total_weight else 0.0) for name in available
    }
    weighted = sum(effective_weights[name] * value for name, value in available.items()) if total_weight else 0.0
    excluded = [name for name, value in scores.items() if value is None]
    raw_weighted = sum(base_weights.get(name, 0.0) * value for name, value in available.items())
    dimension_coverage = len(available) / len(DIMENSIONS)
    comparability = "FULL" if not excluded else "PARTIAL" if len(available) >= 3 else "LOW"

    data_gate = validation.gate
    risk_gate = _risk_gate(reports)
    audit_gate = _audit_gate(reports)
    strategy_approval = (reports.get("auditor") or {}).get("strategy_approval")
    critical_issues: list[str] = []
    if data_gate == "FAIL":
        critical_issues.append("DATA_GATE_FAIL")
    if (reports.get("macro") or {}).get("gdp_check") == "implausible":
        critical_issues.append("MACRO_GDP_SERIES_IMPLAUSIBLE")
    if (reports.get("equity") or {}).get("status") == "insufficient_data":
        critical_issues.append("EQUITY_EVIDENCE_INSUFFICIENT")
    if (reports.get("risk") or {}).get("portfolio_data_status") == "MISSING":
        critical_issues.append("RISK_PORTFOLIO_DATA_MISSING")
    elif (reports.get("risk") or {}).get("portfolio_data_status") == "PARTIAL" and "RISK_PORTFOLIO_HISTORY_MISSING" not in critical_issues:
        critical_issues.append("RISK_PORTFOLIO_HISTORY_MISSING")
    if audit_gate == "FAIL":
        critical_issues.append("STRATEGY_AUDIT_FAILED")
    equity_assets = (reports.get("equity") or {}).get("assets", []) or []
    unverified_assets = [
        str(asset.get("ticker")) for asset in equity_assets
        if isinstance(asset, Mapping) and asset.get("identity_status") != "VERIFIED"
    ]
    if unverified_assets:
        critical_issues.append("INSTRUMENT_IDENTITY_UNVERIFIED")
    if (reports.get("liquidity") or {}).get("status") == "insufficient_data":
        critical_issues.append("LIQUIDITY_DATA_INSUFFICIENT")
    critical_validation_status = "FAIL" if critical_issues else "PASS"
    if critical_issues or data_gate == "FAIL" or risk_gate == "INSUFFICIENT_DATA" or audit_gate == "FAIL":
        decision_eligibility = "BLOCKED"
    elif data_gate == "CONDITIONAL":
        decision_eligibility = "RESTRICTED"
    else:
        decision_eligibility = "FULL"
    timestamp_alignment = getattr(validation, "timestamp_alignment_status", "VERIFIED")
    investment_blockers: list[str] = []
    if critical_validation_status == "FAIL":
        investment_blockers.append("CRITICAL_VALIDATION_FAILED")
    if unverified_assets:
        investment_blockers.append("INSTRUMENT_IDENTITY_UNVERIFIED")
    if audit_gate != "PASS":
        investment_blockers.append("AUDIT_NOT_PASS")
    if risk_gate != "PASS":
        investment_blockers.append("RISK_NOT_APPROVED")
    if data_gate != "PASS":
        investment_blockers.append("DATA_GATE_NOT_PASS")
    if timestamp_alignment != "VERIFIED":
        investment_blockers.append("TIMESTAMP_ALIGNMENT_NOT_VERIFIED")
    investment_eligibility = "ELIGIBLE_FOR_HUMAN_REVIEW" if not investment_blockers else "BLOCKED"
    evidence_checks = {
        "macro_gdp_valid": (reports.get("macro") or {}).get("gdp_check") != "implausible",
        "liquidity_components_complete": not (reports.get("liquidity") or {}).get("missing_components"),
        "bond_inputs_complete": not any("breakeven or TIPS" in item for item in (reports.get("bond") or {}).get("limitations", [])),
        "equity_evidence": (reports.get("equity") or {}).get("status") == "completed",
        "technical_evidence": (reports.get("technical") or {}).get("status") == "completed",
        "portfolio_data": (reports.get("risk") or {}).get("portfolio_data_status") == "COMPLETE",
        "strategy_evidence": (reports.get("auditor") or {}).get("performance_audit") == "PASS",
    }
    evidence_completeness = sum(1 for value in evidence_checks.values() if value) / len(evidence_checks)
    candidate = _classify(weighted, thresholds)
    conflicts = _conflicts(scores, reports, candidate)

    decision = candidate
    reasoning: list[str] = []
    status = "completed"

    if data_gate == "FAIL":
        decision = INSUFFICIENT
        status = "insufficient_data"
        reasoning.append("Data-integrity gate failed: no reliable recommendation is possible.")
    elif risk_gate == "BLOCKED":
        decision = REJECT
        reasoning.append("Risk veto: mandatory portfolio limits are breached; the trade is rejected.")
    elif risk_gate == "INSUFFICIENT_DATA":
        decision = INSUFFICIENT
        status = "insufficient_data"
        reasoning.append("Risk gate: portfolio information is missing, so no trade can be authorized.")
    elif audit_gate == "FAIL":
        decision = WAIT
        reasoning.append("Strategy audit failed: no strategy-based trade is permitted.")
    else:
        reasoning.append(f"Weighted five-dimension score {weighted:+.3f} maps to {candidate}.")
        if candidate in (BUY, STRONG_BUY):
            if "equity" in excluded:
                decision = WAIT
                reasoning.append("Equity evidence is insufficient, so a bullish decision is capped at WAIT.")
            elif audit_gate == "CONDITIONAL_PASS" and candidate == STRONG_BUY:
                decision = BUY
                reasoning.append("Strategy approval is RESEARCH_ONLY; conviction is capped at BUY.")
            elif data_gate != "PASS":
                decision = HOLD
                reasoning.append("Data gate is CONDITIONAL; a bullish decision is capped at HOLD.")
            elif conflicts:
                decision = HOLD
                reasoning.append("Unresolved cross-dimension conflicts cap a bullish decision at HOLD.")
        if decision == STRONG_BUY and risk_gate == "RESTRICTED":
            decision = BUY
            reasoning.append("Risk restrictions cap STRONG_BUY at BUY.")
        if "equity" in excluded and decision in (BUY, STRONG_BUY, HOLD):
            decision = WAIT
            reasoning.append("Equity evidence is insufficient; no new position is authorized (WAIT).")

    if conflicts:
        reasoning.append(f"{len(conflicts)} structured conflict(s) preserved; no score averaging.")
    if risk_gate == "RESTRICTED":
        reasoning.append("Risk gate is restricted: exposure only within the stated restrictions.")
    if excluded:
        reasoning.append(f"Excluded dimensions (no evidence): {', '.join(excluded)}.")

    confidences = [
        report.get("confidence")
        for report in reports.values()
        if isinstance(report, Mapping) and isinstance(report.get("confidence"), (int, float))
    ]
    average_confidence = sum(confidences) / len(confidences) if confidences else 0.0
    confidence = (
        0.45 * average_confidence
        + 0.35 * validation.quality_score
        + 0.20 * (1.0 if audit_gate == "PASS" else 0.0)
    )
    confidence -= 0.04 * len(conflicts)
    if "equity" in excluded:
        confidence -= 0.10
    if risk_gate == "RESTRICTED":
        confidence -= 0.05
    if risk_gate == "INSUFFICIENT_DATA":
        confidence -= 0.15
    if data_gate != "PASS":
        confidence -= 0.05
    confidence = max(0.0, min(1.0, confidence))
    confidence_basis = [
        f"average agent confidence {average_confidence:.2f}",
        f"data quality {validation.quality_score:.2f}",
        f"audit gate {audit_gate}",
        f"{len(conflicts)} unresolved conflicts",
        f"excluded dimensions: {', '.join(excluded) or 'none'}",
    ]

    dimension_confidences = [
        (reports.get(name) or {}).get("confidence")
        for name in available
        if isinstance((reports.get(name) or {}).get("confidence"), (int, float))
    ]
    confidence_dimensions = {
        "data_confidence": round(validation.quality_score, 3),
        "macro_confidence": (reports.get("macro") or {}).get("confidence"),
        "directional_confidence": round(sum(dimension_confidences) / len(dimension_confidences), 3) if dimension_confidences else None,
        "strategy_confidence": 1.0 if audit_gate == "PASS" else 0.5 if audit_gate == "CONDITIONAL_PASS" else 0.0,
        "risk_assessment_confidence": 1.0 if risk_gate == "PASS" else 0.6 if risk_gate == "RESTRICTED" else 0.0,
        "overall_decision_confidence": round(confidence, 3),
    }

    risk_warnings: list[str] = []
    for agent in ("risk", "liquidity", "bond", "auditor"):
        for warning in (reports.get(agent) or {}).get("risks", []) or []:
            risk_warnings.append(f"{agent}: {warning}")

    limitations: list[str] = []
    for path in validation.missing_fields:
        limitations.append(f"missing: {path}")
    for path in validation.stale_fields:
        limitations.append(f"stale: {path}")
    for agent in AGENTS:
        for item in (reports.get(agent) or {}).get("limitations", []) or []:
            limitations.append(f"{agent}: {item}")

    opportunities = _opportunities(reports, decision)
    no_actionable_trade = not opportunities

    result = {
        "agent": "investment_decision_engine",
        "status": status,
        "as_of": to_iso((reports.get("macro") or {}).get("as_of")) if reports else None,
        "market_regime": _market_regime(reports),
        "data_gate": data_gate,
        "risk_gate": risk_gate,
        "audit_gate": audit_gate,
        "strategy_approval": strategy_approval,
        "decision": decision,
        "score": round(weighted, 4),
        "raw_weighted_score": round(raw_weighted, 4),
        "coverage_adjusted_score": round(weighted, 4),
        "dimension_coverage": round(dimension_coverage, 3),
        "score_comparability_status": comparability,
        "critical_issues": critical_issues,
        "evidence_completeness": round(evidence_completeness, 3),
        "evidence_checks": evidence_checks,
        "critical_validation_status": critical_validation_status,
        "decision_eligibility": decision_eligibility,
        "overall_data_quality_score": round(validation.quality_score, 4),
        "candidate": None if decision_eligibility == "BLOCKED" else candidate,
        "candidate_status": (
            "NOT_AUTHORIZED" if decision_eligibility == "BLOCKED"
            else "ANALYTICAL_ONLY" if investment_eligibility == "BLOCKED"
            else "AUTHORIZED"
        ),
        "diagnostic_score": round(weighted, 4),
        "score_is_diagnostic": decision_eligibility == "BLOCKED",
        "timestamp_alignment_status": timestamp_alignment,
        "investment_blockers": investment_blockers,
        "investment_eligibility": investment_eligibility,
        "data_quality_summary": {
            "structural_completeness": round(validation.completeness, 4),
            "evidence_completeness": round(evidence_completeness, 3),
            "freshness": round(validation.components.get("freshness", 0.0), 4),
            "source_validity": round(validation.components.get("source", 0.0), 4),
            "calculation_validity": round(validation.components.get("calculation", 0.0), 4),
            "timestamp_consistency": round(validation.components.get("timestamp", 0.0), 4),
            "critical_validation_status": critical_validation_status,
            "decision_eligibility": decision_eligibility,
            "investment_eligibility": investment_eligibility,
            "timestamp_alignment_status": timestamp_alignment,
        },
        "weights": base_weights,
        "effective_weights": {name: round(value, 4) for name, value in effective_weights.items()},
        "dimension_scores": scores,
        "excluded_dimensions": excluded,
        "layer_scores": {name: value for name, value in scores.items()},
        "agent_assessments": _assessments(reports),
        "conflicts": conflicts,
        "scenarios": _scenarios(reports),
        "opportunities": opportunities,
        "no_actionable_trade": no_actionable_trade,
        "risk_warnings": risk_warnings,
        "confidence": round(confidence, 3),
        "confidence_basis": confidence_basis,
        "confidence_dimensions": confidence_dimensions,
        "human_approval_required": True,
        "reasoning_summary": reasoning,
        "data_quality": validation.status,
        "quality_score": validation.quality_score,
        "limitations": limitations,
    }
    return result