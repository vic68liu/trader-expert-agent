"""Investment research report generation (presentation only)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

from ..contracts import to_iso

FRED_SERIES = {
    "us_cpi_yoy": "CPIAUCSL",
    "us_core_pce_yoy": "PCEPILFE",
    "us_gdp_growth": "GDPC1",
    "us_unemployment": "UNRATE",
    "fed_funds_rate": "DFF",
    "us_3m_yield": "DGS3MO",
    "us_2y_yield": "DGS2",
    "us_5y_yield": "DGS5",
    "us_10y_yield": "DGS10",
    "us_30y_yield": "DGS30",
    "tips_10y": "DFII10",
    "breakeven_5y": "T5YIE",
    "breakeven_10y": "T10YIE",
    "credit_spread": "BAMLH0A0HYM2",
    "credit_spread_ig": "BAMLC0A0CM",
    "dxy": "DTWEXBGS",
    "usd_broad_index": "DTWEXBGS",
    "usdcny": "DEXCHUS",
    "m2": "M2SL",
    "fed_balance_sheet": "WALCL",
    "reverse_repo": "RPONTSYD",
    "treasury_general_account": "WTREGEN",
    "oil": "DCOILWTICO",
    "gold": "NASDAQQGLDI",
}


def _source_references(reports: Mapping[str, Any]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str | None]] = set()
    for report in reports.values():
        for observation in report.get("observations", []) or []:
            if not isinstance(observation, Mapping):
                continue
            field = str(observation.get("field") or "")
            name = field.split(".")[-1]
            series_id = FRED_SERIES.get(name)
            source = observation.get("source") or ("FRED" if series_id else "unknown")
            url = f"https://fred.stlouisfed.org/series/{series_id}" if series_id else None
            seen.add((field, str(source), url))
    return [{"field": field, "source": source, "url": url} for field, source, url in sorted(seen)]


def _provenance(snapshot: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    if not snapshot:
        return []
    data = snapshot.get("data") if isinstance(snapshot.get("data"), Mapping) else {}
    rows: list[dict[str, Any]] = []
    for section in ("macro", "bonds", "liquidity", "commodities"):
        values = data.get(section) if isinstance(data.get(section), Mapping) else {}
        for name, metric in values.items():
            if name == "history" or not isinstance(metric, Mapping):
                continue
            rows.append(
                {
                    "field": f"data.{section}.{name}",
                    "value": metric.get("value"),
                    "observation_date": metric.get("observation_date"),
                    "source": metric.get("source"),
                    "url": (
                        f"https://fred.stlouisfed.org/series/{FRED_SERIES[name]}"
                        if name in FRED_SERIES
                        else None
                    ),
                    "unit": metric.get("unit"),
                    "frequency": metric.get("frequency"),
                }
            )
    return rows


def build_report(
    result: Mapping[str, Any],
    report_type: str = "daily_global_market",
    snapshot: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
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
            f"weighted score {decision.get('score')}; data gate {decision.get('data_gate')} "
            f"(quality {validation.get('quality_score')}), risk gate {decision.get('risk_gate')}, "
            f"audit gate {decision.get('audit_gate')}"
            + ("; NO ACTIONABLE TRADE" if decision.get("no_actionable_trade") else "")
            + "."
        ),
        "macro_outlook": reports.get("macro", {}),
        "liquidity_outlook": reports.get("liquidity", {}),
        "bond_outlook": reports.get("bond", {}),
        "equity_outlook": reports.get("equity", {}),
        "technical_outlook": reports.get("technical", {}),
        "risk_assessment": reports.get("risk", {}),
        "audit": reports.get("auditor", {}),
        "data_quality": validation,
        "evidence_completeness": decision.get("evidence_completeness"),
        "critical_validation_status": decision.get("critical_validation_status"),
        "decision_eligibility": decision.get("decision_eligibility"),
        "candidate": decision.get("candidate"),
        "candidate_status": decision.get("candidate_status"),
        "diagnostic_score": decision.get("diagnostic_score"),
        "data_provenance": _provenance(snapshot),
        "opportunities": decision.get("opportunities", []),
        "scenarios": decision.get("scenarios", {}),
        "final_recommendations": decision.get("opportunities", []),
        "no_actionable_trade": decision.get("no_actionable_trade"),
        "strategy_approval": decision.get("strategy_approval"),
        "confidence": decision.get("confidence"),
        "confidence_basis": decision.get("confidence_basis", []),
        "limitations": decision.get("limitations", []),
        "monitoring_requirements": reports.get("macro", {}).get("watch_indicators", []),
        "source_references": _source_references(reports),
        "aqa": result.get("aqa", {}),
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
    components = validation.get("components", {}) or {}
    lines.append(
        _table(
            [
                ("Gate", validation.get("gate")),
                ("Status", validation.get("status")),
                ("Structural completeness", validation.get("completeness")),
                ("Quality score", validation.get("quality_score")),
                ("Freshness", components.get("freshness")),
                ("Source reliability", components.get("source")),
                ("Calculation validity", components.get("calculation")),
                ("Timestamp consistency", components.get("timestamp")),
                ("Evidence completeness", report.get("evidence_completeness")),
                ("Critical validation", report.get("critical_validation_status")),
                ("Decision eligibility", report.get("decision_eligibility")),
            ]
        )
    )
    if validation.get("missing_fields"):
        lines.append("")
        lines.append("Missing fields: " + ", ".join(validation["missing_fields"]))
    if validation.get("stale_fields"):
        lines.append("")
        lines.append("Stale fields: " + ", ".join(validation["stale_fields"]))
    if report.get("limitations"):
        lines.append("")
        lines.append("Limitations:")
        for item in report["limitations"]:
            lines.append(f"- {item}")
    lines.append("")

    lines.append("## 3. Agent Assessments")
    lines.append("")
    assessments = decision.get("agent_assessments", {})
    lines.append("| Agent | Execution | Analysis | Summary | Confidence | Score |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for agent, info in assessments.items():
        lines.append(
            f"| {agent} | {info.get('status')} | {info.get('analysis_status')} | {_fmt(info.get('summary'))} | {_fmt(info.get('confidence'))} | {_fmt(info.get('score'))} |"
        )
    lines.append("")

    section_map = [
        ("4. Macro Outlook", "macro", ["economic_regime", "global_outlook", "market_implications"]),
        ("5. Liquidity", "liquidity", ["liquidity_regime", "usd_broad_trend", "liquidity_score", "liquidity_calculation_status", "eligible_components", "capital_flows"]),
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
        lines.append(f"### {conflict.get('conflict_id', '')} — {', '.join(conflict.get('agents', []))}")
        lines.append(f"- Issue: {conflict.get('issue') or conflict.get('conflict')}")
        lines.append(f"- Evidence for {conflict.get('agents', ['a'])[0]}: {', '.join(conflict.get('evidence_for_side_a', [])) or 'n/a'}")
        lines.append(f"- Evidence for {conflict.get('agents', ['a', 'b'])[1]}: {', '.join(conflict.get('evidence_for_side_b', [])) or 'n/a'}")
        lines.append(f"- Different horizons: {conflict.get('different_time_horizons')}")
        lines.append(f"- Causal analysis: {conflict.get('causal_analysis')}")
        lines.append(f"- Conditions for side A: {', '.join(conflict.get('conditions_for_side_a', []))}")
        lines.append(f"- Conditions for side B: {', '.join(conflict.get('conditions_for_side_b', []))}")
        lines.append(f"- Resolution: {conflict.get('resolution')}")
        lines.append(f"- Unresolved uncertainty: {conflict.get('unresolved_uncertainty')}")
        lines.append(f"- Decision impact: {conflict.get('decision_impact')}")
        lines.append("")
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
    lines.append(f"- Candidate: {report.get('candidate')} ({report.get('candidate_status')})")
    lines.append(f"- Diagnostic score: {report.get('diagnostic_score')} (not a trade signal)")
    if report.get("no_actionable_trade"):
        lines.append("")
        lines.append("**NO ACTIONABLE TRADE** under the current gates.")
    lines.append("")
    lines.append(f"- Strategy approval: {report.get('strategy_approval') or 'n/a'}")
    lines.append(f"- Confidence: {report.get('confidence')} (not a probability of profit)")
    if report.get("confidence_basis"):
        lines.append("- Confidence basis: " + "; ".join(str(item) for item in report["confidence_basis"]))
    for reason in decision.get("reasoning_summary", []):
        lines.append(f"- {reason}")
    lines.append("")
    lines.append("## 15. Monitoring Requirements")
    lines.append("")
    monitoring = report.get("monitoring_requirements", [])
    lines.append(", ".join(monitoring) if monitoring else "n/a")
    lines.append("")
    lines.append("## 16. Data Provenance")
    lines.append("")
    provenance = report.get("data_provenance", []) or []
    if provenance:
        lines.append("| Field | Value | As of | Source | Unit | Freq |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for item in provenance:
            source = item.get("source")
            if item.get("url"):
                source = f"[{source}]({item.get('url')})"
            lines.append(
                f"| {item.get('field')} | {_fmt(item.get('value'))} | {item.get('observation_date')} | "
                f"{source} | {item.get('unit')} | {item.get('frequency')} |"
            )
    else:
        lines.append("No provenance supplied.")
    lines.append("")
    lines.append("## 17. Source References")
    lines.append("")
    for reference in report.get("source_references", []) or []:
        if isinstance(reference, dict):
            url = reference.get("url")
            label = f"[{reference.get('source')}]({url})" if url else reference.get("source")
            lines.append(f"- {reference.get('field')}: {label}")
    lines.append("")
    lines.append("## 18. Agent Quality Assurance")
    lines.append("")
    aqa = report.get("aqa") or {}
    lines.append(f"**Status:** {aqa.get('status', 'n/a')}")
    for item in aqa.get("checks", []) or []:
        lines.append(f"- {item.get('status')} — {item.get('check')}: {item.get('detail')}")
    lines.append("")
    lines.append("---")
    lines.append("This report is an investment research document, not an execution instruction.")
    return "\n".join(lines)