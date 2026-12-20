"""Single self-contained HTML with every output of a run."""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..contracts import to_iso

DECISION_COLORS = {
    "STRONG_BUY": "#1f9d55",
    "BUY": "#38a169",
    "HOLD": "#718096",
    "WAIT": "#d69e2e",
    "SELL": "#dd6b20",
    "STRONG_SELL": "#c53030",
    "INSUFFICIENT_DATA": "#805ad5",
}

KEY_FIELDS = (
    "status",
    "confidence",
    "data_quality",
    "economic_regime",
    "liquidity_regime",
    "dxy_trend",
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


def _e(value: Any) -> str:
    return html.escape("n/a" if value is None else str(value))


def _fmt(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return "n/a" if value is None else str(value)


def _json_block(value: Any, label: str = "Raw JSON") -> str:
    return (
        f"<details><summary>{_e(label)}</summary>"
        f"<pre class='json'>{_e(json.dumps(value, indent=2, ensure_ascii=False, default=str))}</pre></details>"
    )


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]], empty: str = "None.") -> str:
    if not rows:
        return f"<p class='muted'>{_e(empty)}</p>"
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{_e(cell)}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _cards(decision: Mapping[str, Any], validation: Mapping[str, Any]) -> str:
    value = decision.get("decision", "INSUFFICIENT_DATA")
    color = DECISION_COLORS.get(str(value), "#2d3748")
    items = [
        ("Decision", value, color),
        ("Regime", decision.get("market_regime"), "#2d3748"),
        ("Score", f"{decision.get('score'):+.3f}" if isinstance(decision.get("score"), (int, float)) else "n/a", "#2d3748"),
        ("Confidence", f"{decision.get('confidence'):.3f}" if isinstance(decision.get("confidence"), (int, float)) else "n/a", "#2d3748"),
        ("Data gate", decision.get("data_gate"), "#2d3748"),
        ("Risk gate", decision.get("risk_gate"), "#2d3748"),
        ("Audit gate", decision.get("audit_gate"), "#2d3748"),
        ("Completeness", validation.get("completeness"), "#2d3748"),
    ]
    return "".join(
        f"<div class='card'><div class='label'>{_e(label)}</div><div class='value' style='color:{color}'>{_e(text)}</div></div>"
        for label, text, color in items
    )


def _layer_bars(layers: Mapping[str, Any]) -> str:
    rows = []
    for name, value in layers.items():
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        width = min(100.0, abs(value) * 100.0)
        color = "#38a169" if value >= 0 else "#e53e3e"
        rows.append(
            f"<div class='bar-row'><span>{_e(name)}</span>"
            f"<span class='track'><span class='fill' style='width:{width:.1f}%;background:{color}'></span></span>"
            f"<span class='num'>{value:+.2f}</span></div>"
        )
    return "".join(rows) or "<p class='muted'>No layer scores.</p>"


def _snapshot_sections(snapshot: Mapping[str, Any] | None) -> str:
    if not snapshot:
        return "<p class='muted'>No snapshot supplied.</p>"
    data = snapshot.get("data") if isinstance(snapshot.get("data"), Mapping) else {}
    blocks = []
    for section in ("macro", "bonds", "liquidity", "commodities"):
        values = data.get(section) if isinstance(data.get(section), Mapping) else {}
        rows = []
        for name, metric in values.items():
            if name == "history" or not isinstance(metric, Mapping):
                continue
            rows.append(
                [
                    name,
                    metric.get("value"),
                    metric.get("observation_date"),
                    metric.get("source"),
                    metric.get("unit"),
                    metric.get("frequency"),
                ]
            )
        blocks.append(f"<h3>{_e(section.title())}</h3>" + _table(["Metric", "Value", "Observed", "Source", "Unit", "Freq"], rows))

    equities = data.get("equities") if isinstance(data.get("equities"), list) else []
    eq_rows = []
    for item in equities:
        price = item.get("price")
        if isinstance(price, Mapping):
            price = price.get("value")
        eq_rows.append([item.get("ticker"), item.get("asset_type"), item.get("sector"), price])
    blocks.append("<h3>Equities</h3>" + _table(["Ticker", "Type", "Sector", "Price"], eq_rows))

    history = data.get("price_history") if isinstance(data.get("price_history"), Mapping) else {}
    hist_rows = []
    for ticker, bars in history.items():
        if not isinstance(bars, list) or not bars:
            continue
        hist_rows.append([ticker, len(bars), bars[0].get("date"), bars[-1].get("date"), bars[-1].get("close")])
    blocks.append("<h3>Price history</h3>" + _table(["Ticker", "Bars", "First", "Last", "Last close"], hist_rows))

    signals = data.get("signals") if isinstance(data.get("signals"), list) else []
    sig_rows = [
        [item.get("ticker"), item.get("signal"), item.get("strategy"), _fmt(item.get("params"))] for item in signals
    ]
    blocks.append("<h3>Signals</h3>" + _table(["Ticker", "Signal", "Strategy", "Params"], sig_rows))
    blocks.append(_json_block(snapshot, "Raw snapshot JSON"))
    return "".join(blocks)


def _agent_sections(reports: Mapping[str, Any]) -> str:
    blocks = []
    for agent in ("macro", "liquidity", "bond", "equity", "technical", "risk", "auditor"):
        report = reports.get(agent) or {}
        rows = [[field, _fmt(report.get(field))] for field in KEY_FIELDS if field in report]
        findings = "".join(f"<li>{_e(item)}</li>" for item in report.get("findings", []) or []) or "<li>None.</li>"
        risks = "".join(f"<li>{_e(item)}</li>" for item in report.get("risks", []) or []) or "<li>None.</li>"
        limits = "".join(f"<li>{_e(item)}</li>" for item in report.get("limitations", []) or []) or "<li>None.</li>"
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
        blocks.append(
            f"<section><h2>{_e(agent.title())} agent</h2>"
            f"{_table(['Field', 'Value'], rows)}"
            f"<h3>Findings</h3><ul>{findings}</ul>"
            f"<h3>Risks</h3><ul>{risks}</ul>"
            f"<h3>Limitations</h3><ul>{limits}</ul>"
            f"<h3>Evidence</h3>{_table(['Claim', 'Value', 'Calculation', 'Source', 'Observed'], evidence)}"
            f"<h3>Observations</h3>{_table(['Field', 'Value', 'Unit', 'Observed', 'Source'], observations)}"
            f"{_json_block(report, f'{agent.title()} raw JSON')}</section>"
        )
    return "".join(blocks)


def _ledger_section(ledger: Sequence[Mapping[str, Any]] | None) -> str:
    if not ledger:
        return "<p class='muted'>No ledger records supplied.</p>"
    rows = []
    for item in ledger:
        outcome = item.get("outcome") or {}
        rows.append(
            [
                item.get("rec_id"),
                item.get("timestamp"),
                item.get("ticker"),
                item.get("direction"),
                item.get("entry_reference_price"),
                item.get("status"),
                outcome.get("return_pct"),
                outcome.get("alpha_pct"),
            ]
        )
    return _table(["ID", "Timestamp", "Ticker", "Direction", "Entry", "Status", "Return %", "Alpha %"], rows)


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
    value = decision.get("decision")

    conflicts = [
        [", ".join(item.get("agents", [])), item.get("conflict"), item.get("resolution")]
        for item in decision.get("conflicts", []) or []
        if isinstance(item, Mapping)
    ]
    opportunities = [
        [item.get("asset"), item.get("direction"), item.get("horizon"), ", ".join(item.get("entry_conditions", []) or []),
         ", ".join(item.get("exit_conditions", []) or []), item.get("risk_reward")]
        for item in decision.get("opportunities", []) or []
        if isinstance(item, Mapping)
    ]
    scenarios = [
        [name, scenario.get("expected_market_behavior"), ", ".join(scenario.get("beneficiaries", []) or []),
         ", ".join(scenario.get("losers", []) or []), ", ".join(scenario.get("invalidation", []) or [])]
        for name, scenario in (decision.get("scenarios") or {}).items()
        if isinstance(scenario, Mapping)
    ]
    warnings = "".join(f"<li>{_e(item)}</li>" for item in decision.get("risk_warnings", []) or []) or "<li>None.</li>"
    reasons = "".join(f"<li>{_e(item)}</li>" for item in decision.get("reasoning_summary", []) or []) or "<li>None.</li>"
    issues = [
        [item.get("severity"), item.get("code"), item.get("field"), item.get("message")]
        for item in validation.get("issues", []) or []
        if isinstance(item, Mapping)
    ]

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ margin:0; font-family:-apple-system,"Segoe UI",Roboto,sans-serif; background:#1a202c; color:#e2e8f0; }}
  header {{ padding:22px 30px; background:#2d3748; border-bottom:1px solid #4a5568; }}
  header h1 {{ margin:0 0 4px; font-size:21px; }}
  header p {{ margin:0; color:#a0aec0; font-size:12px; }}
  main {{ padding:22px 30px; display:grid; gap:20px; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(140px,1fr)); gap:10px; }}
  .card {{ background:#2d3748; border:1px solid #4a5568; border-radius:9px; padding:12px 14px; }}
  .card .label {{ color:#a0aec0; font-size:11px; text-transform:uppercase; letter-spacing:.04em; }}
  .card .value {{ font-size:19px; font-weight:700; margin-top:3px; word-break:break-word; }}
  section {{ background:#2d3748; border:1px solid #4a5568; border-radius:9px; padding:16px 18px; }}
  h2 {{ font-size:15px; margin:0 0 10px; color:#cbd5e0; }}
  h3 {{ font-size:13px; margin:14px 0 6px; color:#a0aec0; }}
  table {{ width:100%; border-collapse:collapse; font-size:12px; }}
  th,td {{ text-align:left; padding:6px 7px; border-bottom:1px solid #4a5568; vertical-align:top; word-break:break-word; }}
  th {{ color:#a0aec0; }}
  ul {{ margin:0; padding-left:18px; font-size:12.5px; line-height:1.55; }}
  .bar-row {{ display:grid; grid-template-columns:110px 1fr 60px; gap:8px; align-items:center; margin:5px 0; font-size:12.5px; }}
  .track {{ background:#4a5568; height:9px; border-radius:5px; overflow:hidden; }}
  .fill {{ display:block; height:100%; }}
  .num {{ text-align:right; color:#a0aec0; }}
  details {{ margin:8px 0; }}
  summary {{ cursor:pointer; color:#90cdf4; font-size:12.5px; }}
  pre.json {{ background:#1a202c; border:1px solid #4a5568; border-radius:6px; padding:10px; overflow:auto; max-height:420px; font-size:11.5px; }}
  .muted {{ color:#718096; font-size:12.5px; }}
  footer {{ padding:16px 30px 30px; color:#718096; font-size:11.5px; }}
</style></head>
<body>
<header><h1>{_e(title)}</h1>
<p>As of {_e(decision.get('as_of'))} · generated {_e(generated)} · decision-support only, human approval required</p></header>
<main>
  <div class="cards">{_cards(decision, validation)}</div>

  <section><h2>Data quality</h2>
    {_table(['Gate','Status','Completeness'], [(validation.get('gate'), validation.get('status'), validation.get('completeness'))])}
    {_table(['Severity','Code','Field','Message'], issues)}
  </section>

  <section><h2>Layer scores</h2>{_layer_bars(decision.get('layer_scores') or {})}</section>

  <section><h2>Decision</h2>
    <h3>Reasoning</h3><ul>{reasons}</ul>
    <h3>Conflicts</h3>{_table(['Agents','Conflict','Resolution'], conflicts)}
    <h3>Opportunities</h3>{_table(['Asset','Direction','Horizon','Entry','Exit','R:R'], opportunities)}
    <h3>Scenarios</h3>{_table(['Case','Behavior','Beneficiaries','Losers','Invalidation'], scenarios)}
    <h3>Risk warnings</h3><ul>{warnings}</ul>
  </section>

  <section><h2>Snapshot data</h2>{_snapshot_sections(snapshot)}</section>

  <section><h2>Ledger</h2>{_ledger_section(ledger)}</section>

  {_agent_sections(reports)}

  <section><h2>Full result JSON</h2>{_json_block(result, 'result')}</section>
</main>
<footer>Generated by FTEA. Decision <b>{_e(value)}</b>. This is research output, not an execution instruction.</footer>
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