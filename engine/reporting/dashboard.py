"""Static HTML monitoring dashboard (stdlib only)."""

from __future__ import annotations

import html
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

DECISION_COLORS = {
    "STRONG_BUY": "#1f9d55",
    "BUY": "#38a169",
    "HOLD": "#718096",
    "WAIT": "#d69e2e",
    "SELL": "#dd6b20",
    "STRONG_SELL": "#c53030",
    "INSUFFICIENT_DATA": "#805ad5",
}


def _text(value: Any) -> str:
    return html.escape("n/a" if value is None else str(value))


def _score(value: Any) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value:+.3f}"
    return "n/a"


def _card(title: str, value: str, color: str = "#2d3748") -> str:
    return (
        f'<div class="card"><div class="card-title">{_text(title)}</div>'
        f'<div class="card-value" style="color:{color}">{_text(value)}</div></div>'
    )


def _layer_bars(layer_scores: Mapping[str, Any]) -> str:
    rows = []
    for name, value in layer_scores.items():
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        width = min(100, abs(value) * 100)
        color = "#38a169" if value >= 0 else "#e53e3e"
        rows.append(
            f'<div class="bar-row"><span class="bar-label">{_text(name)}</span>'
            f'<span class="bar-track"><span class="bar-fill" style="width:{width:.1f}%;background:{color}"></span></span>'
            f'<span class="bar-value">{value:+.2f}</span></div>'
        )
    return "\n".join(rows)


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    head = "".join(f"<th>{_text(item)}</th>" for item in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{_text(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f'<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def build_dashboard(result: Mapping[str, Any], title: str = "FTEA Market Dashboard") -> str:
    decision = result.get("decision") or {}
    reports = result.get("reports") or {}
    validation = result.get("validation") or {}
    decision_value = decision.get("decision", "INSUFFICIENT_DATA")
    color = DECISION_COLORS.get(str(decision_value), "#2d3748")

    cards = [
        _card("Decision", str(decision_value), color),
        _card("Market regime", str(decision.get("market_regime", "n/a"))),
        _card("Weighted score", _score(decision.get("score"))),
        _card("Data gate", str(decision.get("data_gate", "n/a"))),
        _card("Risk gate", str(decision.get("risk_gate", "n/a"))),
        _card("Audit gate", str(decision.get("audit_gate", "n/a"))),
        _card("Confidence", _score(decision.get("confidence"))),
        _card("Completeness", _score(validation.get("completeness"))),
    ]

    assessments = decision.get("agent_assessments") or {}
    assessment_rows = [
        [name, info.get("status"), info.get("summary"), _score(info.get("confidence")), _score(info.get("score"))]
        for name, info in assessments.items()
        if isinstance(info, Mapping)
    ]

    conflict_items = "".join(
        f"<li><strong>{_text(', '.join(conflict.get('agents', [])))}</strong>: "
        f"{_text(conflict.get('conflict'))}<br><em>Resolution:</em> {_text(conflict.get('resolution'))}</li>"
        for conflict in decision.get("conflicts", [])
        if isinstance(conflict, Mapping)
    ) or "<li>No material conflicts.</li>"

    opportunity_rows = [
        [
            item.get("asset"),
            item.get("direction"),
            item.get("horizon"),
            ", ".join(item.get("entry_conditions", []) or []),
            ", ".join(item.get("exit_conditions", []) or []),
        ]
        for item in decision.get("opportunities", [])
        if isinstance(item, Mapping)
    ]

    scenario_rows = [
        [name, scenario.get("expected_market_behavior"), ", ".join(scenario.get("beneficiaries", []))]
        for name, scenario in (decision.get("scenarios") or {}).items()
        if isinstance(scenario, Mapping)
    ]

    risk_warnings = "".join(f"<li>{_text(warning)}</li>" for warning in decision.get("risk_warnings", [])) or "<li>None.</li>"
    reasons = "".join(f"<li>{_text(reason)}</li>" for reason in decision.get("reasoning_summary", []))

    generated = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    as_of = decision.get("as_of") or "n/a"

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_text(title)}</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ margin: 0; font-family: -apple-system, "Segoe UI", Roboto, sans-serif; background: #1a202c; color: #e2e8f0; }}
  header {{ padding: 24px 32px; background: #2d3748; border-bottom: 1px solid #4a5568; }}
  header h1 {{ margin: 0 0 4px; font-size: 22px; }}
  header p {{ margin: 0; color: #a0aec0; font-size: 13px; }}
  main {{ padding: 24px 32px; display: grid; gap: 24px; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }}
  .card {{ background: #2d3748; border: 1px solid #4a5568; border-radius: 10px; padding: 14px 16px; }}
  .card-title {{ color: #a0aec0; font-size: 12px; text-transform: uppercase; letter-spacing: .04em; }}
  .card-value {{ font-size: 22px; font-weight: 700; margin-top: 4px; }}
  section {{ background: #2d3748; border: 1px solid #4a5568; border-radius: 10px; padding: 18px 20px; }}
  section h2 {{ margin: 0 0 12px; font-size: 16px; color: #cbd5e0; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 7px 8px; border-bottom: 1px solid #4a5568; vertical-align: top; }}
  th {{ color: #a0aec0; font-weight: 600; }}
  ul {{ margin: 0; padding-left: 20px; font-size: 13px; line-height: 1.6; }}
  .bar-row {{ display: grid; grid-template-columns: 110px 1fr 60px; align-items: center; gap: 8px; margin: 6px 0; font-size: 13px; }}
  .bar-track {{ background: #4a5568; height: 10px; border-radius: 5px; overflow: hidden; }}
  .bar-fill {{ display: block; height: 100%; }}
  .bar-value {{ text-align: right; color: #a0aec0; }}
  footer {{ padding: 16px 32px 32px; color: #718096; font-size: 12px; }}
</style>
</head>
<body>
<header>
  <h1>{_text(title)}</h1>
  <p>As of {_text(as_of)} · generated {_text(generated)} · decision-support only, human approval required</p>
</header>
<main>
  <div class="cards">{''.join(cards)}</div>

  <section>
    <h2>Layer scores</h2>
    {_layer_bars(decision.get("layer_scores") or {})}
  </section>

  <section>
    <h2>Agent assessments</h2>
    {_table(["Agent", "Status", "Summary", "Confidence", "Score"], assessment_rows)}
  </section>

  <section>
    <h2>Conflicts</h2>
    <ul>{conflict_items}</ul>
  </section>

  <section>
    <h2>Trading opportunities</h2>
    {_table(["Asset", "Direction", "Horizon", "Entry", "Exit"], opportunity_rows) if opportunity_rows else "<p>No actionable opportunity under the current gates.</p>"}
  </section>

  <section>
    <h2>Scenarios</h2>
    {_table(["Case", "Expected behavior", "Beneficiaries"], scenario_rows)}
  </section>

  <section>
    <h2>Risk warnings</h2>
    <ul>{risk_warnings}</ul>
  </section>

  <section>
    <h2>Decision reasoning</h2>
    <ul>{reasons or '<li>n/a</li>'}</ul>
  </section>
</main>
<footer>
  This dashboard is an investment research document, not an execution instruction.
  Data sources and timestamps are recorded in the underlying report JSON.
</footer>
</body>
</html>
"""


def write_dashboard(result: Mapping[str, Any], path: str | Path, title: str = "FTEA Market Dashboard") -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build_dashboard(result, title), encoding="utf-8")
    return target