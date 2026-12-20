"""Single self-contained HTML with every output of a run (professional layout)."""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

DECISION_CLASS = {
    "STRONG_BUY": "buy",
    "BUY": "buy",
    "HOLD": "hold",
    "WAIT": "wait",
    "SELL": "sell",
    "STRONG_SELL": "sell",
    "INSUFFICIENT_DATA": "insufficient",
}

GATE_CLASS = {
    "PASS": "pass",
    "PARTIAL": "partial",
    "FAIL": "fail",
    "OPEN": "pass",
    "PASS": "pass",
    "RESTRICTED": "partial",
    "VETO": "fail",
    "BLOCKED": "fail",
    "INSUFFICIENT_DATA": "insufficient",
    "REJECTED": "fail",
    "APPROVED": "pass",
    "APPROVED_WITH_RESTRICTIONS": "partial",
}

KEY_FIELDS = (
    "data_quality",
    "economic_regime",
    "liquidity_regime",
    "usd_broad_trend",
    "yield_curve",
    "real_yields",
    "duration_outlook",
    "credit_conditions",
    "market_outlook",
    "trend",
    "momentum",
    "volatility",
    "support_levels",
    "resistance_levels",
    "entry_conditions",
    "exit_conditions",
    "risk_decision",
    "portfolio_risk",
    "position_sizing",
    "max_drawdown",
    "var_95",
    "expected_shortfall_95",
    "stress_test",
    "audit_result",
    "severity",
    "backtest",
    "signal_validation",
    "bias_checks",
)

AGENT_ORDER = ("macro", "liquidity", "bond", "equity", "technical", "risk", "auditor")


def _e(value: Any) -> str:
    return html.escape("n/a" if value is None else str(value))


def _fmt(value: Any, limit: int = 400) -> str:
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False, default=str)
    else:
        text = "n/a" if value is None else str(value)
    return text if len(text) <= limit else text[:limit] + "…"


def _badge(value: Any, kind: str | None = None) -> str:
    text = "n/a" if value is None else str(value)
    key = (kind or text).upper()
    css = DECISION_CLASS.get(key) or GATE_CLASS.get(key)
    if css is None:
        lowered = text.lower()
        if lowered in ("high", "critical"):
            css = "fail"
        elif lowered in ("major", "medium", "elevated", "moderate"):
            css = "partial"
        elif lowered in ("low", "completed", "verified"):
            css = "pass"
        else:
            css = "neutral"
    return f"<span class='badge {css}'>{_e(text)}</span>"


def _json_block(value: Any, label: str = "Raw JSON") -> str:
    return (
        f"<details class='raw'><summary>{_e(label)}</summary>"
        f"<pre>{_e(json.dumps(value, indent=2, ensure_ascii=False, default=str))}</pre></details>"
    )


def _table(
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    numeric: Sequence[int] = (),
    empty: str = "None.",
) -> str:
    if not rows:
        return f"<p class='empty'>{_e(empty)}</p>"
    num = set(numeric)
    head = "".join(
        f"<th class='{'num' if index in num else ''}'>{_e(item)}</th>" for index, item in enumerate(headers)
    )
    body = "".join(
        "<tr>"
        + "".join(
            f"<td class='{'num' if index in num else ''}'>{_e(cell)}</td>" for index, cell in enumerate(row)
        )
        + "</tr>"
        for row in rows
    )
    return f"<div class='table-wrap'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def _list(items: Sequence[Any], empty: str = "None.") -> str:
    if not items:
        return f"<p class='empty'>{_e(empty)}</p>"
    return "<ul>" + "".join(f"<li>{_e(item)}</li>" for item in items) + "</ul>"


def _kv(pairs: Sequence[tuple[str, Any]]) -> str:
    if not pairs:
        return "<p class='empty'>None.</p>"
    cells = "".join(f"<div class='kv-item'><dt>{_e(key)}</dt><dd>{_e(_fmt(value, 260))}</dd></div>" for key, value in pairs)
    return f"<dl class='kv'>{cells}</dl>"


def _layer_bars(layers: Mapping[str, Any]) -> str:
    rows = []
    for name, value in layers.items():
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        width = min(100.0, abs(value) * 100.0)
        color = "#0f766e" if value >= 0 else "#b91c1c"
        rows.append(
            f"<div class='bar'><span class='bar-name'>{_e(name)}</span>"
            f"<span class='bar-track'><span class='bar-fill' style='width:{width:.1f}%;background:{color}'></span></span>"
            f"<span class='bar-num'>{value:+.2f}</span></div>"
        )
    return "".join(rows) or "<p class='empty'>No layer scores.</p>"


def _kpis(decision: Mapping[str, Any], validation: Mapping[str, Any]) -> str:
    score = decision.get("score")
    confidence = decision.get("confidence")
    items = [
        ("Decision", _badge(decision.get("decision"), decision.get("decision")), ""),
        ("Regime", _e(decision.get("market_regime")), ""),
        ("Score", f"{score:+.3f}" if isinstance(score, (int, float)) else "n/a", ""),
        ("Confidence", f"{confidence:.3f}" if isinstance(confidence, (int, float)) else "n/a", ""),
        ("Data gate", _badge(decision.get("data_gate"), decision.get("data_gate")), ""),
        ("Risk gate", _badge(decision.get("risk_gate"), decision.get("risk_gate")), ""),
        ("Audit gate", _badge(decision.get("audit_gate"), decision.get("audit_gate")), ""),
        ("Completeness", _e(validation.get("completeness")), ""),
        ("Quality score", _e(validation.get("quality_score")), ""),
        ("Evidence", _e(decision.get("evidence_completeness")), ""),
        ("Eligibility", _badge(decision.get("decision_eligibility"), decision.get("decision_eligibility")), ""),
    ]
    return "".join(
        f"<div class='kpi'><div class='kpi-label'>{_e(label)}</div><div class='kpi-value'>{value}</div></div>"
        for label, value, _ in items
    )


def _issues(validation: Mapping[str, Any]) -> str:
    rows = [
        [_badge(item.get("severity")), item.get("code"), item.get("field"), item.get("message")]
        for item in validation.get("issues", []) or []
        if isinstance(item, Mapping)
    ]
    table = _table(["Severity", "Code", "Field", "Message"], rows, empty="No data-quality issues.")
    components = validation.get("components") if isinstance(validation.get("components"), Mapping) else {}
    component_rows = [[key, value] for key, value in components.items()]
    return table + "<h3>Quality components</h3>" + _table(["Component", "Value"], component_rows, numeric=(1,))


def _metric_sections(snapshot: Mapping[str, Any] | None) -> str:
    if not snapshot:
        return "<p class='empty'>No snapshot supplied.</p>"
    data = snapshot.get("data") if isinstance(snapshot.get("data"), Mapping) else {}
    cards = []
    for section in ("macro", "bonds", "liquidity", "commodities"):
        values = data.get(section) if isinstance(data.get(section), Mapping) else {}
        rows = [
            [
                name,
                metric.get("value"),
                (metric.get("observation_date") or "")[:10],
                metric.get("source"),
                metric.get("unit"),
                metric.get("frequency"),
            ]
            for name, metric in values.items()
            if name != "history" and isinstance(metric, Mapping)
        ]
        cards.append(
            f"<div class='subpanel'><h3>{_e(section.title())}</h3>"
            + _table(["Metric", "Value", "As of", "Source", "Unit", "Freq"], rows, numeric=(1,))
            + "</div>"
        )

    equities = data.get("equities") if isinstance(data.get("equities"), list) else []
    eq_rows = []
    for item in equities:
        price = item.get("price")
        if isinstance(price, Mapping):
            price = price.get("value")
        eq_rows.append([item.get("ticker"), item.get("asset_type"), item.get("sector"), price])
    cards.append(
        "<div class='subpanel'><h3>Equities</h3>"
        + _table(["Ticker", "Type", "Sector", "Price"], eq_rows, numeric=(3,))
        + "</div>"
    )

    history = data.get("price_history") if isinstance(data.get("price_history"), Mapping) else {}
    hist_rows = [
        [ticker, len(bars), bars[0].get("date"), bars[-1].get("date"), bars[-1].get("close")]
        for ticker, bars in history.items()
        if isinstance(bars, list) and bars
    ]
    cards.append(
        "<div class='subpanel'><h3>Price history</h3>"
        + _table(["Ticker", "Bars", "First", "Last", "Last close"], hist_rows, numeric=(1, 4))
        + "</div>"
    )

    signals = data.get("signals") if isinstance(data.get("signals"), list) else []
    sig_rows = [[item.get("ticker"), item.get("signal"), item.get("strategy"), _fmt(item.get("params"))] for item in signals]
    cards.append(
        "<div class='subpanel'><h3>Signals</h3>"
        + _table(["Ticker", "Signal", "Strategy", "Params"], sig_rows)
        + "</div>"
    )

    display = dict(snapshot)
    display_data = dict(data)
    price_history = display_data.get("price_history")
    if isinstance(price_history, Mapping):
        display_data["price_history"] = {
            ticker: (bars[-3:] if isinstance(bars, list) else bars) for ticker, bars in price_history.items()
        }
    display["data"] = display_data
    return (
        "<div class='grid-2'>" + "".join(cards) + "</div>"
        + _json_block(display, "Raw snapshot JSON (price history truncated to 3 bars)")
    )


def _agent_card(agent: str, report: Mapping[str, Any]) -> str:
    status = report.get("status")
    confidence = report.get("confidence")
    headline = ""
    for field in ("findings",):
        values = report.get(field) or []
        if values:
            headline = str(values[0])
            break
    if not headline:
        headline = str(report.get("economic_regime") or report.get("liquidity_regime") or report.get("risk_decision") or report.get("audit_result") or "")
    pairs = [(field.replace("_", " ").title(), report.get(field)) for field in KEY_FIELDS if field in report]
    evidence = [
        [item.get("claim"), item.get("value"), item.get("calculation"), item.get("source"), item.get("observation_date")]
        for item in report.get("evidence", []) or []
        if isinstance(item, Mapping)
    ]
    observations = [
        [item.get("field"), item.get("value"), item.get("unit"), item.get("observation_date"), item.get("source")]
        for item in report.get("observations", []) or []
        if isinstance(item, Mapping)
    ]
    conf = f"{confidence:.2f}" if isinstance(confidence, (int, float)) else "n/a"
    return f"""<details class='agent'>
  <summary>
    <span class='agent-name'>{_e(agent.title())} agent</span>
    {_badge(status, status)}
    <span class='agent-conf'>analysis {_e(report.get('analysis_status') or status)} · confidence {conf}</span>
    <span class='agent-headline'>{_e(_fmt(headline, 160))}</span>
  </summary>
  <div class='agent-body'>
    {_kv(pairs)}
    <div class='grid-3'>
      <div><h4>Findings</h4>{_list(report.get('findings') or [])}</div>
      <div><h4>Risks</h4>{_list(report.get('risks') or [])}</div>
      <div><h4>Limitations</h4>{_list(report.get('limitations') or [])}</div>
    </div>
    <details class='raw'><summary>Evidence and observations</summary>
      <h4>Evidence</h4>{_table(['Claim', 'Value', 'Calculation', 'Source', 'Observed'], evidence)}
      <h4>Observations</h4>{_table(['Field', 'Value', 'Unit', 'Observed', 'Source'], observations, numeric=(1,))}
    </details>
    {_json_block(report, 'Raw JSON')}
  </div>
</details>"""


def _risk_audit(reports: Mapping[str, Any]) -> str:
    risk = reports.get("risk") or {}
    audit = reports.get("auditor") or {}
    sizing = risk.get("position_sizing") if isinstance(risk.get("position_sizing"), Mapping) else {}
    sizing_rows = [[key.replace("_", " ").title(), value] for key, value in sizing.items()]
    backtest = audit.get("backtest") if isinstance(audit.get("backtest"), Mapping) else {}
    backtest_rows = [[key.replace("_", " ").upper(), value] for key, value in backtest.items()]
    stress = risk.get("stress_test") if isinstance(risk.get("stress_test"), list) else []
    stress_rows = [[item.get("scenario"), item.get("impact_pct")] for item in stress if isinstance(item, Mapping)]
    return f"""<div class='grid-2'>
  <div class='subpanel'>
    <h3>Risk <span class='spacer'></span>{_badge(risk.get('risk_decision'), risk.get('risk_decision'))}</h3>
    {('<p class="muted">Portfolio capital is an assumed default, not user-confirmed.</p>' if risk.get('portfolio_assumed') else '')}
    {_table(['Item', 'Value'], sizing_rows, numeric=(1,))}
    <h4>Stress tests</h4>{_table(['Scenario', 'Impact %'], stress_rows, numeric=(1,))}
  </div>
  <div class='subpanel'>
    <h3>Audit <span class='spacer'></span>{_badge(audit.get('audit_result'), audit.get('audit_result'))}</h3>
    {_table(['Dimension', 'Result'], [['Signal reproducibility', audit.get('signal_audit')], ['Backtest performance', audit.get('performance_audit')], ['Robustness', audit.get('robustness')], ['Strategy approval', audit.get('strategy_approval')]])}
    {_table(['Metric', 'Value'], backtest_rows, numeric=(1,))}
  </div>
</div>"""


def _ledger_section(ledger: Sequence[Mapping[str, Any]] | None) -> str:
    if not ledger:
        return "<p class='empty'>No ledger records supplied.</p>"
    rows = []
    for item in ledger:
        outcome = item.get("outcome") or {}
        rows.append(
            [
                item.get("rec_id"),
                str(item.get("timestamp") or "")[:10],
                item.get("ticker"),
                item.get("direction"),
                item.get("entry_reference_price"),
                _badge(item.get("status"), "completed" if item.get("status") == "closed" else "neutral"),
                outcome.get("return_pct"),
                outcome.get("alpha_pct"),
            ]
        )
    return _table(["ID", "Date", "Ticker", "Direction", "Entry", "Status", "Return %", "Alpha %"], rows, numeric=(4, 6, 7))


def build_full_report(
    result: Mapping[str, Any],
    snapshot: Mapping[str, Any] | None = None,
    ledger: Sequence[Mapping[str, Any]] | None = None,
    title: str = "FTEA Full Report",
) -> str:
    decision = result.get("decision") or {}
    reports = result.get("reports") or {}
    validation = result.get("validation") or {}
    generated = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    conflicts = [
        [", ".join(item.get("agents", [])), item.get("issue") or item.get("conflict"), item.get("causal_analysis"), item.get("resolution"), item.get("unresolved_uncertainty"), item.get("decision_impact")]
        for item in decision.get("conflicts", []) or []
        if isinstance(item, Mapping)
    ]
    opportunities = [
        [
            item.get("asset"),
            _badge(item.get("direction"), item.get("direction")),
            item.get("horizon"),
            ", ".join(item.get("entry_conditions", []) or []),
            ", ".join(item.get("exit_conditions", []) or []),
            item.get("risk_reward"),
        ]
        for item in decision.get("opportunities", []) or []
        if isinstance(item, Mapping)
    ]
    scenario_cards = []
    for name, scenario in (decision.get("scenarios") or {}).items():
        if not isinstance(scenario, Mapping):
            continue
        scenario_cards.append(
            f"<div class='scenario'><h4>{_e(name.title())} case</h4>"
            f"<p>{_e(scenario.get('expected_market_behavior'))}</p>"
            f"<p class='muted'>Beneficiaries: {_e(', '.join(scenario.get('beneficiaries', []) or []))}</p>"
            f"<p class='muted'>Losers: {_e(', '.join(scenario.get('losers', []) or []))}</p>"
            f"<p class='muted'>Invalidation: {_e(', '.join(scenario.get('invalidation', []) or []))}</p></div>"
        )
    agents = "".join(_agent_card(agent, reports.get(agent) or {}) for agent in AGENT_ORDER)

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<style>
  :root {{ --bg:#f5f6f8; --panel:#fff; --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --navy:#0f172a; --brand:#1d4ed8; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink); font-family:-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif; font-size:14px; line-height:1.5; }}
  .wrap {{ max-width:1120px; margin:0 auto; padding:0 24px; }}
  header.hero {{ background:var(--navy); color:#e2e8f0; padding:30px 0 26px; }}
  .kicker {{ text-transform:uppercase; letter-spacing:.12em; font-size:11px; color:#94a3b8; }}
  h1 {{ margin:6px 0 6px; font-size:26px; letter-spacing:-.01em; color:#fff; }}
  .meta {{ color:#94a3b8; font-size:12.5px; }}
  .hero-row {{ display:flex; align-items:center; gap:14px; margin-top:16px; flex-wrap:wrap; }}
  .hero-note {{ color:#94a3b8; font-size:12px; }}
  nav.toc {{ position:sticky; top:0; z-index:10; background:rgba(255,255,255,.95); border-bottom:1px solid var(--line); backdrop-filter:blur(6px); }}
  nav.toc .wrap {{ display:flex; gap:18px; overflow-x:auto; padding-top:11px; padding-bottom:11px; }}
  nav.toc a {{ color:var(--muted); text-decoration:none; font-size:12.5px; font-weight:600; white-space:nowrap; }}
  nav.toc a:hover {{ color:var(--brand); }}
  main {{ padding:22px 0 10px; }}
  section.panel {{ background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:20px 22px; margin-bottom:18px; box-shadow:0 1px 2px rgba(15,23,42,.04); }}
  section.panel > h2 {{ margin:0 0 16px; font-size:16px; letter-spacing:-.01em; }}
  h3 {{ font-size:13px; margin:16px 0 8px; color:#334155; text-transform:uppercase; letter-spacing:.04em; }}
  h4 {{ font-size:12.5px; margin:12px 0 6px; color:#475569; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(130px,1fr)); gap:10px; }}
  .kpi {{ background:#f8fafc; border:1px solid var(--line); border-radius:8px; padding:11px 13px; }}
  .kpi-label {{ color:var(--muted); font-size:10.5px; text-transform:uppercase; letter-spacing:.06em; }}
  .kpi-value {{ font-size:17px; font-weight:700; margin-top:4px; }}
  .grid-2 {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; }}
  .grid-3 {{ display:grid; grid-template-columns:repeat(3,1fr); gap:14px; }}
  .subpanel {{ border:1px solid var(--line); border-radius:8px; padding:14px 15px; background:#fff; }}
  .subpanel h3 {{ margin-top:0; display:flex; align-items:center; gap:8px; }}
  .spacer {{ flex:1; }}
  .table-wrap {{ overflow-x:auto; }}
  table {{ width:100%; border-collapse:collapse; font-size:12.5px; }}
  th,td {{ text-align:left; padding:7px 9px; border-bottom:1px solid var(--line); vertical-align:top; word-break:break-word; }}
  th {{ color:var(--muted); font-weight:600; font-size:11px; text-transform:uppercase; letter-spacing:.04em; background:#f8fafc; }}
  td.num, th.num {{ text-align:right; font-variant-numeric:tabular-nums; }}
  tbody tr:nth-child(even) {{ background:#fbfcfe; }}
  ul {{ margin:6px 0 0; padding-left:18px; }}
  li {{ margin:2px 0; }}
  .badge {{ display:inline-block; padding:1px 8px; border-radius:999px; font-size:11px; font-weight:700; white-space:nowrap; }}
  .badge.buy,.badge.pass {{ color:#065f46; background:#d1fae5; }}
  .badge.sell,.badge.fail {{ color:#991b1b; background:#fee2e2; }}
  .badge.wait,.badge.partial {{ color:#92400e; background:#fef3c7; }}
  .badge.hold,.badge.neutral {{ color:#334155; background:#e2e8f0; }}
  .badge.insufficient {{ color:#5b21b6; background:#ede9fe; }}
  .bar {{ display:grid; grid-template-columns:110px 1fr 60px; gap:10px; align-items:center; margin:6px 0; }}
  .bar-name {{ color:#475569; font-size:12.5px; }}
  .bar-track {{ height:8px; background:#eef2f7; border-radius:5px; overflow:hidden; }}
  .bar-fill {{ display:block; height:100%; border-radius:5px; }}
  .bar-num {{ text-align:right; color:var(--muted); font-variant-numeric:tabular-nums; font-size:12px; }}
  .callout {{ border-left:3px solid var(--brand); background:#f8fafc; padding:10px 14px; border-radius:6px; }}
  .muted {{ color:var(--muted); font-size:12.5px; }}
  .empty {{ color:#94a3b8; font-size:12.5px; font-style:italic; }}
  dl.kv {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:10px 18px; margin:0; }}
  .kv-item dt {{ color:var(--muted); font-size:10.5px; text-transform:uppercase; letter-spacing:.05em; }}
  .kv-item dd {{ margin:2px 0 0; font-size:12.5px; word-break:break-word; }}
  details.agent {{ border:1px solid var(--line); border-radius:9px; margin-bottom:10px; background:#fff; }}
  details.agent > summary {{ list-style:none; cursor:pointer; display:grid; grid-template-columns:150px auto 120px 1fr; gap:10px; align-items:center; padding:12px 15px; }}
  details.agent > summary::-webkit-details-marker {{ display:none; }}
  details.agent[open] > summary {{ border-bottom:1px solid var(--line); }}
  .agent-name {{ font-weight:700; font-size:13px; }}
  .agent-conf {{ color:var(--muted); font-size:12px; }}
  .agent-headline {{ color:#475569; font-size:12.5px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
  .agent-body {{ padding:6px 15px 15px; }}
  .scenario {{ border:1px solid var(--line); border-radius:8px; padding:12px 14px; background:#fbfcfe; }}
  .scenario h4 {{ margin-top:0; }}
  .scenarios {{ display:grid; grid-template-columns:repeat(3,1fr); gap:12px; }}
  details.raw {{ margin:12px 0 0; }}
  details.raw > summary {{ cursor:pointer; color:var(--brand); font-size:12px; font-weight:600; }}
  pre {{ background:#0f172a; color:#e2e8f0; border-radius:8px; padding:13px; overflow:auto; max-height:420px; font-size:11.5px; line-height:1.5; }}
  footer {{ color:#94a3b8; font-size:12px; padding:8px 0 34px; }}
  @media (max-width:820px) {{
    .grid-2, .grid-3, .scenarios {{ grid-template-columns:1fr; }}
    details.agent > summary {{ grid-template-columns:1fr auto; }}
    .agent-headline {{ grid-column:1 / -1; white-space:normal; }}
  }}
  @media print {{
    nav.toc, details.raw, footer {{ display:none; }}
    body {{ background:#fff; }}
    section.panel {{ break-inside:avoid; box-shadow:none; }}
    details.agent {{ break-inside:avoid; }}
    details.agent > * {{ display:block; }}
  }}
</style></head>
<body>
<header class="hero"><div class="wrap">
  <div class="kicker">FTEA · Investment Research</div>
  <h1>{_e(title)}</h1>
  <div class="meta">As of {_e(decision.get('as_of'))} · Generated {_e(generated)}</div>
  <div class="hero-row">{_badge(decision.get('decision'), decision.get('decision'))}
    <span class="hero-note">Decision-support only · human approval required before execution</span></div>
</div></header>

<nav class="toc"><div class="wrap">
  <a href="#summary">Summary</a><a href="#decision">Decision</a><a href="#data">Snapshot data</a>
  <a href="#risk">Risk &amp; audit</a><a href="#agents">Agent reports</a><a href="#ledger">Ledger</a><a href="#aqa">Quality assurance</a><a href="#appendix">Appendix</a>
</div></nav>

<main class="wrap">
  <section class="panel" id="summary">
    <h2>Summary</h2>
    <div class="kpis">{_kpis(decision, validation)}</div>
    <div class="grid-2" style="margin-top:18px">
      <div><h3>Layer scores</h3>{_layer_bars(decision.get('layer_scores') or {})}</div>
      <div><h3>Data quality</h3>{_issues(validation)}</div>
    </div>
  </section>

  <section class="panel" id="decision">
    <h2>Decision</h2>
    {('<div class="callout"><b>NO ACTIONABLE TRADE</b> under the current gates.</div>' if decision.get('no_actionable_trade') else '')}
    <div class="callout"><h4 style="margin-top:0">Reasoning</h4>{_list(decision.get('reasoning_summary') or [])}</div>
    <h3>Confidence</h3><p class="muted">{_e(decision.get('confidence'))} — {_e('; '.join(decision.get('confidence_basis', []) or []))}</p>
    <h3>Conflicts</h3>{_table(['Agents', 'Issue', 'Causal analysis', 'Resolution', 'Unresolved', 'Impact'], conflicts, empty='No material conflicts.')}
    <h3>Opportunities</h3>{_table(['Asset', 'Direction', 'Horizon', 'Entry', 'Exit', 'R:R'], opportunities, numeric=(5,), empty='No actionable opportunity under the current gates.')}
    <h3>Scenarios</h3><div class="scenarios">{''.join(scenario_cards) or "<p class='empty'>None.</p>"}</div>
    <h3>Risk warnings</h3>{_list(decision.get('risk_warnings') or [])}
  </section>

  <section class="panel" id="data">
    <h2>Snapshot data</h2>
    {_metric_sections(snapshot)}
  </section>

  <section class="panel" id="risk">
    <h2>Risk &amp; audit</h2>
    {_risk_audit(reports)}
  </section>

  <section class="panel" id="agents">
    <h2>Agent reports</h2>
    <p class="muted">Expand a row for findings, risks, evidence and raw JSON.</p>
    {agents}
  </section>

  <section class="panel" id="ledger">
    <h2>Ledger</h2>
    {_ledger_section(ledger)}
  </section>

  <section class="panel" id="aqa">
    <h2>Agent quality assurance {_badge((result.get('aqa') or {}).get('status'))}</h2>
    {_table(['Layer', 'Result'], [
        ['Technical validation', (result.get('aqa') or {}).get('technical_validation')],
        ['Business validation', (result.get('aqa') or {}).get('business_validation')],
        ['Investment eligibility', (result.get('aqa') or {}).get('investment_eligibility')],
        ['Overall', (result.get('aqa') or {}).get('overall_status')],
    ])}
    {_table(['Check', 'Layer', 'Status', 'Detail'], [[item.get('check'), item.get('layer'), item.get('status'), item.get('detail')] for item in (result.get('aqa') or {}).get('checks', []) if isinstance(item, Mapping)])}
  </section>

  <section class="panel" id="appendix">
    <h2>Full result JSON</h2>
    {_json_block(result, 'Full result JSON')}
  </section>
</main>
<footer class="wrap">Generated by FTEA. Decision {_badge(decision.get('decision'), decision.get('decision'))}. Research output, not an execution instruction.</footer>
</body></html>"""


def write_full_report(
    result: Mapping[str, Any],
    path: str | Path,
    snapshot: Mapping[str, Any] | None = None,
    ledger: Sequence[Mapping[str, Any]] | None = None,
    title: str = "FTEA Full Report",
) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build_full_report(result, snapshot, ledger, title), encoding="utf-8")
    return target