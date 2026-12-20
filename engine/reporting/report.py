"""Investment research report generation (presentation only)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

from ..contracts import to_iso


def build_report(result: Mapping[str, Any], report_type: str = "daily_global_market") -> dict[str, Any]:
    decision = result.get("decision") or {}
    reports = result.get("reports") or {}
    validation = result.get("validation") or {}
    now = datetime.now(timezone.utc)
    report_id = f"FTEA-{now.strftime('%Y%m%d-%H%M%S')}"
    return {
        "report_id": report_id,
        "report_type": report_type,
        "generation_time": to_iso(now),
        "market_regime": decision.get("market_regime"),
        "executive_summary": (
            f"Decision {decision.get('decision')} in a {decision.get('market_regime')} regime; "
            f"weighted score {decision.get('score')}; data gate {decision.get('data_gate')}, "
            f"risk gate {decision.get('risk_gate')}."
        ),
        "macro_outlook": reports.get("macro", {}),
        "liquidity_outlook": reports.get("liquidity", {}),
        "bond_outlook": reports.get("bond", {}),
        "equity_outlook": reports.get("equity", {}),
        "technical_outlook": reports.get("technical", {}),
        "risk_assessment": reports.get("risk", {}),
        "audit": reports.get("auditor", {}),
        "data_quality": validation,
        "opportunities": decision.get("opportunities", []),
        "scenarios": decision.get("scenarios", {}),
        "final_recommendations": decision.get("opportunities", []),
        "monitoring_requirements": reports.get("macro", {}).get("watch_indicators", []),
        "source_references": [
            observation.get("source")
            for report in reports.values()
            for observation in report.get("observations", [])
            if observation.get("source")
        ],
    }


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:+.3f}" if -1.0 <= value <= 1.0 else f"{value:.2f}"
    return str(value)


def _table(rows: list[tuple[str, Any]]) -> str:
    lines = ["| Item | Value |", "| --- | --- |"]
    lines.extend(f"| {key} | {_fmt(value)} |" for key, value in rows)
    return "\n".join(lines)


def render_markdown(report: Mapping[str, Any], result: Mapping[str, Any] | None = None) -> str:
    decision = (result or {}).get("decision") or {}
    reports = (result or {}).get("reports") or {}
    lines: list[str] = []

    lines.append(f"# Investment Research Report — {report['report_id']}")
    lines.append("")
    lines.append(f"**Generated:** {report['generation_time']}  ")
    lines.append(f"**Market regime:** {report.get('market_regime')}  ")
    lines.append(f"**Decision:** **{decision.get('decision', 'n/a')}**  ")
    lines.append("")
    lines.append("## 1. Executive Summary")
    lines.append("")
    lines.append(report.get("executive_summary", ""))
    lines.append("")
    lines.append("> Decision-support only. Human approval is required before any execution.")
    lines.append("")

    lines.append("## 2. Data Quality and Limitations")
    lines.append("")
    validation = report.get("data_quality", {})
    lines.append(_table([("Gate", validation.get("gate")), ("Status", validation.get("status")), ("Completeness", validation.get("completeness"))]))
    if validation.get("missing_fields"):
        lines.append("")
        lines.append("Missing fields: " + ", ".join(validation["missing_fields"]))
    if validation.get("stale_fields"):
        lines.append("")
        lines.append("Stale fields: " + ", ".join(validation["stale_fields"]))
    lines.append("")

    lines.append("## 3. Agent Assessments")
    lines.append("")
    assessments = decision.get("agent_assessments", {})
    lines.append("| Agent | Status | Summary | Confidence | Score |")
    lines.append("| --- | --- | --- | --- | --- |")
    for agent, info in assessments.items():
        lines.append(
            f"| {agent} | {info.get('status')} | {_fmt(info.get('summary'))} | {_fmt(info.get('confidence'))} | {_fmt(info.get('score'))} |"
        )
    lines.append("")

    section_map = [
        ("4. Macro Outlook", "macro", ["economic_regime", "global_outlook", "market_implications"]),
        ("5. Liquidity", "liquidity", ["liquidity_regime", "dxy_trend", "capital_flows"]),
        ("6. Bonds", "bond", ["yield_curve", "real_yields", "duration_outlook", "credit_conditions"]),
        ("7. Equities", "equity", ["market_outlook", "sector_analysis"]),
        ("8. Technical", "technical", ["ticker", "trend", "momentum", "volatility", "support_levels", "resistance_levels"]),
    ]
    for title, key, fields in section_map:
        lines.append(f"## {title}")
        lines.append("")
        report_data = reports.get(key) or {}
        rows = [(field, report_data.get(field)) for field in fields]
        lines.append(_table(rows))
        for finding in report_data.get("findings", []):
            lines.append(f"- {finding}")
        lines.append("")

    lines.append("## 9. Risk Assessment")
    lines.append("")
    risk = reports.get("risk") or {}
    lines.append(
        _table(
            [
                ("Risk decision", risk.get("risk_decision")),
                ("Portfolio risk", risk.get("portfolio_risk")),
                ("Max drawdown", risk.get("max_drawdown")),
                ("Concentration", risk.get("concentration_risk")),
            ]
        )
    )
    for warning in risk.get("risks", []):
        lines.append(f"- {warning}")
    lines.append("")

    lines.append("## 10. Trading-System Audit")
    lines.append("")
    audit = reports.get("auditor") or {}
    lines.append(_table([("Audit result", audit.get("audit_result")), ("Severity", audit.get("severity")), ("Strategy", audit.get("strategy_name"))]))
    for finding in audit.get("findings", []):
        lines.append(f"- {finding}")
    lines.append("")

    lines.append("## 11. Conflicts")
    lines.append("")
    conflicts = decision.get("conflicts", [])
    if not conflicts:
        lines.append("No material cross-agent conflicts detected.")
    for conflict in conflicts:
        lines.append(f"- **{', '.join(conflict.get('agents', []))}**: {conflict.get('conflict')}")
        lines.append(f"  - Resolution: {conflict.get('resolution')}")
    lines.append("")

    lines.append("## 12. Trading Opportunities")
    lines.append("")
    opportunities = report.get("opportunities", [])
    if not opportunities:
        lines.append("No actionable opportunity under the current gates.")
    for item in opportunities:
        lines.append(f"### {item.get('asset')} — {item.get('direction')}")
        lines.append(f"- Horizon: {item.get('horizon')}")
        lines.append(f"- Entry: {', '.join(item.get('entry_conditions', [])) or 'n/a'}")
        lines.append(f"- Exit: {', '.join(item.get('exit_conditions', [])) or 'n/a'}")
        lines.append(f"- Risk/reward: {_fmt(item.get('risk_reward'))}")
        lines.append("")

    lines.append("## 13. Scenarios")
    lines.append("")
    for name, scenario in (report.get("scenarios") or {}).items():
        if not isinstance(scenario, dict):
            continue
        lines.append(f"### {name.title()} case")
        lines.append(f"- Behavior: {scenario.get('expected_market_behavior')}")
        lines.append(f"- Beneficiaries: {', '.join(scenario.get('beneficiaries', []))}")
        lines.append(f"- Losers: {', '.join(scenario.get('losers', []))}")
        lines.append(f"- Invalidation: {', '.join(scenario.get('invalidation', []))}")
        lines.append("")

    lines.append("## 14. Final Recommendation")
    lines.append("")
    lines.append(f"**{decision.get('decision', 'n/a')}**")
    lines.append("")
    for reason in decision.get("reasoning_summary", []):
        lines.append(f"- {reason}")
    lines.append("")
    lines.append("## 15. Monitoring Requirements")
    lines.append("")
    monitoring = report.get("monitoring_requirements", [])
    lines.append(", ".join(monitoring) if monitoring else "n/a")
    lines.append("")
    lines.append("---")
    lines.append("This report is an investment research document, not an execution instruction.")
    return "\n".join(lines)