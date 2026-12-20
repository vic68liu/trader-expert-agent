"""Investment Decision Engine: gates, weighted layers, conflicts, scenarios."""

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
INSUFFICIENT = "INSUFFICIENT_DATA"

AGENTS = ["macro", "liquidity", "bond", "equity", "technical", "risk", "auditor"]


def _score(reports: Mapping[str, Mapping[str, Any]], key: str, field: str) -> float:
    report = reports.get(key) or {}
    value = report.get(field)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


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
        return "VETO"
    if decision == "APPROVED_WITH_RESTRICTIONS":
        return "RESTRICTED"
    if decision == "INSUFFICIENT_DATA" or decision is None:
        return "INSUFFICIENT_DATA"
    return "OPEN"


def _audit_gate(reports: Mapping[str, Mapping[str, Any]]) -> str:
    auditor = reports.get("auditor") or {}
    return str(auditor.get("audit_result") or "INSUFFICIENT_DATA")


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


def _conflicts(layer_scores: Mapping[str, float]) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    names = list(layer_scores)
    for index, first in enumerate(names):
        for second in names[index + 1 :]:
            first_score = layer_scores[first]
            second_score = layer_scores[second]
            if first_score >= 0.15 and second_score <= -0.15:
                conflicts.append(
                    {
                        "agents": [first, second],
                        "conflict": f"{first} is positive ({first_score:+.2f}) while {second} is negative ({second_score:+.2f})",
                        "resolution": "Require the negative factor to stabilize or improve the risk/reward before adding exposure",
                    }
                )
            elif first_score <= -0.15 and second_score >= 0.15:
                conflicts.append(
                    {
                        "agents": [first, second],
                        "conflict": f"{first} is negative ({first_score:+.2f}) while {second} is positive ({second_score:+.2f})",
                        "resolution": "Treat the positive factor as unconfirmed until the negative factor reverses",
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
            "invalidation": ["liquidity deteriorates again", "breakout fails and reverses"],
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
            "triggering_conditions": [
                "growth deteriorates into recession",
                "credit spreads widen",
                "risk limits are breached",
            ],
            "expected_market_behavior": "Equities decline and volatility rises; capital preservation dominates.",
            "beneficiaries": ["government bonds", "USD", "gold"],
            "losers": ["equities", "credit", "leveraged positions"],
            "invalidation": ["policy easing restores liquidity and growth"],
        },
    }


def _opportunities(reports: Mapping[str, Mapping[str, Any]], risk_gate: str) -> list[dict[str, Any]]:
    if risk_gate == "VETO":
        return []
    equity = reports.get("equity") or {}
    technical = reports.get("technical") or {}
    technical_by_ticker = {
        asset["ticker"]: asset for asset in technical.get("assets", []) if isinstance(asset, Mapping)
    }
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
        entry: dict[str, Any] = {
            "status": report.get("status", "unavailable"),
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
    weights = config.normalized_weights()
    thresholds = config.thresholds

    macro_score = _score(reports, "macro", "macro_score")
    liquidity_score = _score(reports, "liquidity", "liquidity_score")
    bond_score = _score(reports, "bond", "bond_score")
    equity_score = _score(reports, "equity", "fundamental_score")
    technical_score = _score(reports, "technical", "technical_score")
    risk_score = _score(reports, "risk", "risk_score")

    fundamentals_score = (equity_score + bond_score) / 2.0
    layer_scores = {
        "macro": round(macro_score, 3),
        "liquidity": round(liquidity_score, 3),
        "fundamentals": round(fundamentals_score, 3),
        "technical": round(technical_score, 3),
        "risk": round(risk_score, 3),
    }

    weighted = (
        weights.get("macro", 0) * macro_score
        + weights.get("liquidity", 0) * liquidity_score
        + weights.get("fundamentals", 0) * fundamentals_score
        + weights.get("technical", 0) * technical_score
        + weights.get("risk", 0) * risk_score
    )

    data_gate = validation.gate
    risk_gate = _risk_gate(reports)
    audit_gate = _audit_gate(reports)
    signals_checked = (reports.get("auditor") or {}).get("signal_validation", {}).get("signals_checked", 0)
    conflicts = _conflicts(layer_scores)
    candidate = _classify(weighted, thresholds)

    status = "completed"
    decision = candidate
    reasoning: list[str] = []
    if data_gate == "FAIL":
        decision = INSUFFICIENT
        status = "insufficient_data"
        reasoning.append("Data-integrity gate failed: no reliable recommendation is possible.")
    elif risk_gate == "VETO":
        decision = WAIT
        reasoning.append("Risk veto: mandatory portfolio limits are breached, so no new exposure is approved.")
    elif audit_gate == "FAIL" and signals_checked:
        decision = WAIT
        reasoning.append("Trading-system audit failed: signals cannot be treated as validated.")
    else:
        reasoning.append(f"Weighted layer score {weighted:+.3f} maps to {candidate}.")

    if conflicts:
        reasoning.append(f"{len(conflicts)} cross-agent conflict(s) preserved rather than averaged away.")
    if risk_gate == "RESTRICTED":
        reasoning.append("Risk gate is restricted: exposure is allowed only within the stated restrictions.")

    if decision in (STRONG_BUY, BUY) and risk_gate in ("VETO", "INSUFFICIENT_DATA"):
        decision = WAIT

    confidences = [
        report.get("confidence")
        for report in reports.values()
        if isinstance(report, Mapping) and isinstance(report.get("confidence"), (int, float))
    ]
    average_confidence = sum(confidences) / len(confidences) if confidences else 0.0
    penalty = 0.05 * len(conflicts)
    confidence = max(0.0, min(1.0, average_confidence * 0.6 + validation.completeness * 0.4 - penalty))
    if data_gate == "FAIL":
        confidence = 0.0

    risk_warnings: list[str] = []
    for agent in ("risk", "liquidity", "bond", "auditor"):
        for warning in (reports.get(agent) or {}).get("risks", []) or []:
            risk_warnings.append(f"{agent}: {warning}")

    opportunities = _opportunities(reports, risk_gate)
    if decision in (WAIT, INSUFFICIENT) and risk_gate == "VETO":
        opportunities = []

    result = {
        "agent": "investment_decision_engine",
        "status": status,
        "as_of": to_iso((reports.get("macro") or {}).get("as_of")) if reports else None,
        "market_regime": _market_regime(reports),
        "data_gate": data_gate,
        "risk_gate": risk_gate,
        "audit_gate": audit_gate,
        "decision": decision,
        "score": round(weighted, 4),
        "weights": weights,
        "layer_scores": layer_scores,
        "agent_assessments": _assessments(reports),
        "conflicts": conflicts,
        "scenarios": _scenarios(reports),
        "opportunities": opportunities,
        "risk_warnings": risk_warnings,
        "confidence": round(confidence, 3),
        "human_approval_required": True,
        "reasoning_summary": reasoning,
        "data_quality": validation.status,
        "limitations": list(validation.missing_fields),
    }
    return result