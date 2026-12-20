"""Guardrailed narrative layer on top of the deterministic engine.

An optional external narrator (an LLM) may rewrite the prose, but the engine
still owns the decision. The guardrail rejects any narrative that drops or
contradicts the decision.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Mapping

DECISIONS = ("STRONG_BUY", "BUY", "HOLD", "WAIT", "SELL", "STRONG_SELL", "INSUFFICIENT_DATA")
Narrator = Callable[[str], str]

DECISION_PATTERN = re.compile(
    r"(?:decis\w*|decid\w*|recommend\w*|rating|stance)\b[^.\n]{0,40}?"
    r"\b(STRONG[ _]BUY|STRONG[ _]SELL|INSUFFICIENT[ _]DATA|BUY|SELL|HOLD|WAIT)\b",
    re.IGNORECASE,
)


class NarrativeGuardrailError(ValueError):
    pass


def _declared_decisions(text: str) -> list[str]:
    return [match.group(1).upper().replace(" ", "_") for match in DECISION_PATTERN.finditer(text)]


def verify_narrative(text: str, decision: str) -> tuple[bool, str]:
    if not isinstance(text, str) or not text.strip():
        return False, "narrative is empty"
    if decision not in DECISIONS:
        return False, f"unknown decision {decision!r}"
    declared = _declared_decisions(text)
    if not declared:
        return False, f"narrative does not state the engine decision {decision}"
    contradictions = [token for token in declared if token != decision]
    if contradictions:
        return False, f"narrative contradicts the engine decision with {sorted(set(contradictions))}"
    return True, "ok"


def _assessments(result: Mapping[str, Any]) -> Mapping[str, Any]:
    return (result.get("decision") or {}).get("agent_assessments") or {}


def build_prompt(result: Mapping[str, Any]) -> str:
    decision = result.get("decision") or {}
    reports = result.get("reports") or {}
    lines = [
        "You are the narrative writer for a professional investment research report.",
        "Use ONLY the structured facts below. Do not invent data and do not change the decision.",
        f"The engine decision is exactly: {decision.get('decision')}",
        f"Market regime: {decision.get('market_regime')}",
        f"Data gate: {decision.get('data_gate')}, risk gate: {decision.get('risk_gate')}, audit gate: {decision.get('audit_gate')}",
        f"Layer scores: {decision.get('layer_scores')}",
        f"Conflicts: {decision.get('conflicts')}",
        f"Risk warnings: {decision.get('risk_warnings')}",
        f"Opportunities: {decision.get('opportunities')}",
    ]
    for agent in ("macro", "liquidity", "bond", "equity", "technical", "risk", "auditor"):
        report = reports.get(agent) or {}
        lines.append(f"{agent}: status={report.get('status')} findings={report.get('findings')} risks={report.get('risks')}")
    lines.append(
        "Write a concise Markdown narrative with sections: Executive Summary, Evidence, Conflicts, "
        "Risks, and Monitoring. State the engine decision verbatim. Return Markdown only."
    )
    return "\n".join(lines)


def deterministic_narrative(result: Mapping[str, Any]) -> str:
    decision = result.get("decision") or {}
    reports = result.get("reports") or {}
    decision_value = decision.get("decision")
    lines = [
        f"## Decision\n\nThe engine decision is **{decision_value}** in a **{decision.get('market_regime')}** regime.",
        f"Data gate **{decision.get('data_gate')}**, risk gate **{decision.get('risk_gate')}**, "
        f"audit gate **{decision.get('audit_gate')}**, weighted score {decision.get('score')}, "
        f"confidence {decision.get('confidence')}.",
    ]

    lines.append("\n## Evidence")
    for agent in ("macro", "liquidity", "bond", "equity", "technical", "risk", "auditor"):
        report = reports.get(agent) or {}
        findings = report.get("findings") or []
        if findings:
            lines.append(f"- **{agent}**: " + " ".join(str(item) for item in findings))

    conflicts = decision.get("conflicts") or []
    lines.append("\n## Conflicts")
    if conflicts:
        for conflict in conflicts:
            agents = ", ".join(conflict.get("agents", []))
            lines.append(f"- {agents}: {conflict.get('conflict')} Resolution: {conflict.get('resolution')}")
    else:
        lines.append("- No material cross-agent conflicts.")

    lines.append("\n## Risks")
    warnings = decision.get("risk_warnings") or []
    if warnings:
        lines.extend(f"- {warning}" for warning in warnings)
    else:
        lines.append("- No material risk warnings.")

    lines.append("\n## Monitoring")
    monitoring = (reports.get("macro") or {}).get("watch_indicators") or []
    lines.append("- " + (", ".join(monitoring) if monitoring else "n/a"))

    lines.append("\n_This narrative is decision-support only; human approval is required._")
    text = "\n".join(lines)
    ok, reason = verify_narrative(text, str(decision_value))
    if not ok:
        raise NarrativeGuardrailError(reason)
    return text


def narrate(result: Mapping[str, Any], narrator: Narrator | None = None) -> dict[str, Any]:
    decision = str((result.get("decision") or {}).get("decision"))
    prompt = build_prompt(result)
    if narrator is None:
        text = deterministic_narrative(result)
        mode = "deterministic"
    else:
        text = narrator(prompt)
        mode = "external"
    ok, reason = verify_narrative(text, decision)
    if not ok:
        raise NarrativeGuardrailError(reason)
    return {
        "decision": decision,
        "mode": mode,
        "guardrail_ok": ok,
        "narrative": text,
        "prompt": prompt if mode == "external" else None,
    }