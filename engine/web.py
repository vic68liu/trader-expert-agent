"""Local web UI/API for ETF onboarding (stdlib http.server).

Local-only by design: binds 127.0.0.1 and has no authentication.
"""

from __future__ import annotations

import html
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import parse_qs, urlparse

from .onboarding import run_etf
from .providers import ProviderError
from .store import connect as db_connect
from .store import get_report as db_get_report
from .store import list_runs as db_list_runs

PROVIDERS = ("sina", "eastmoney", "akshare", "yahoo", "stooq")


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def render_index(config: Mapping[str, Any], runs: list[dict[str, Any]] | None = None, error: str | None = None) -> str:
    provider_options = "".join(
        f"<option value='{name}'{' selected' if name == config.get('price_provider') else ''}>{name}</option>"
        for name in PROVIDERS
    )
    run_rows = "".join(
        "<tr>"
        f"<td>{_e(run.get('run_date'))}</td>"
        f"<td>{_e(run.get('decision'))}</td>"
        f"<td>{_e(run.get('ticker', run.get('dataset_id')))}</td>"
        f"<td>{_e(run.get('run_id'))}</td>"
        f"<td>{'<a href=\"/report/' + _e(run.get('run_id')) + '\">open</a>' if run.get('has_report') else 'n/a'}</td>"
        "</tr>"
        for run in (runs or [])
    ) or "<tr><td colspan='5' class='muted'>No runs yet.</td></tr>"
    alert = f"<div class='alert'>{_e(error)}</div>" if error else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>FTEA · ETF Analysis</title>
<style>
  :root {{ --bg:#f5f6f8; --panel:#fff; --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --brand:#1d4ed8; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink); font-family:-apple-system,"Segoe UI",Roboto,Arial,sans-serif; }}
  .wrap {{ max-width:960px; margin:0 auto; padding:28px 22px 48px; }}
  .kicker {{ text-transform:uppercase; letter-spacing:.12em; font-size:11px; color:var(--muted); }}
  h1 {{ margin:4px 0 6px; font-size:24px; }}
  .lead {{ color:var(--muted); font-size:13px; margin-bottom:20px; }}
  .panel {{ background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:20px 22px; margin-bottom:18px; box-shadow:0 1px 2px rgba(15,23,42,.04); }}
  .grid {{ display:grid; grid-template-columns:repeat(3,1fr); gap:12px 16px; }}
  .field {{ display:flex; flex-direction:column; gap:5px; }}
  .field.wide {{ grid-column:span 2; }}
  label {{ font-size:11px; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); }}
  input,select {{ border:1px solid #cbd5e1; border-radius:7px; padding:9px 10px; font-size:13px; background:#fff; }}
  input:focus,select:focus {{ outline:2px solid #bfdbfe; border-color:var(--brand); }}
  .actions {{ margin-top:16px; display:flex; align-items:center; gap:12px; }}
  button {{ background:var(--brand); color:#fff; border:0; border-radius:7px; padding:10px 18px; font-size:13px; font-weight:700; cursor:pointer; }}
  button:hover {{ background:#1e40af; }}
  .hint {{ color:var(--muted); font-size:12px; }}
  .alert {{ background:#fef2f2; color:#991b1b; border:1px solid #fecaca; border-radius:7px; padding:9px 12px; font-size:12.5px; margin-bottom:14px; }}
  table {{ width:100%; border-collapse:collapse; font-size:12.5px; }}
  th,td {{ text-align:left; padding:7px 9px; border-bottom:1px solid var(--line); }}
  th {{ color:var(--muted); font-size:11px; text-transform:uppercase; letter-spacing:.04em; }}
  a {{ color:var(--brand); text-decoration:none; }} a:hover {{ text-decoration:underline; }}
  .muted {{ color:var(--muted); }}
  code {{ background:#eef2f7; padding:1px 6px; border-radius:5px; font-size:12px; }}
  @media (max-width:760px) {{ .grid {{ grid-template-columns:1fr; }} .field.wide {{ grid-column:span 1; }} }}
</style></head><body><div class="wrap">
  <div class="kicker">FTEA · Investment Research</div>
  <h1>ETF analysis</h1>
  <div class="lead">Enter an instrument number. The server fetches data, runs every agent,
  saves the run to the database and returns the full research page.</div>
  {alert}
  <div class="panel">
    <form method="post" action="/run">
      <div class="grid">
        <div class="field"><label for="ticker">Instrument number</label>
          <input id="ticker" name="ticker" placeholder="e.g. 510300" required autofocus></div>
        <div class="field"><label for="name">Name (optional)</label><input id="name" name="name" placeholder="沪深300ETF"></div>
        <div class="field"><label for="sector">Sector (optional)</label><input id="sector" name="sector" placeholder="broad_market"></div>
        <div class="field"><label for="benchmark">Benchmark (optional)</label><input id="benchmark" name="benchmark" placeholder="510050"></div>
        <div class="field"><label for="capital">Capital</label><input id="capital" name="capital" type="number" step="1000" value="{_e(config.get('capital', 1_000_000))}"></div>
        <div class="field"><label for="price_provider">Price source</label><select id="price_provider" name="price_provider">{provider_options}</select></div>
        <div class="field"><label for="start">Start (optional)</label><input id="start" name="start" placeholder="20230101"></div>
        <div class="field"><label for="end">End (optional)</label><input id="end" name="end" placeholder="20261218"></div>
        <div class="field"><label for="price_csv">Local price CSV (optional)</label><input id="price_csv" name="price_csv" placeholder="path/to/prices.csv"></div>
      </div>
      <div class="actions">
        <button type="submit">Analyze</button>
        <span class="hint">Local server · decision-support only · no trade execution</span>
      </div>
    </form>
  </div>
  <div class="panel">
    <h2 style="margin:0 0 10px;font-size:15px">Recent runs</h2>
    <table><thead><tr><th>Date</th><th>Decision</th><th>Dataset</th><th>Run</th><th>Report</th></tr></thead>
    <tbody>{run_rows}</tbody></table>
  </div>
  <p class="muted" style="font-size:12px">API: <code>POST /api/run</code> with form or JSON
  <code>{{"ticker":"510300"}}</code>. Health: <code>GET /health</code>.</p>
</div></body></html>"""


def _run_from_config(config: Mapping[str, Any], form: Mapping[str, Any]) -> dict[str, Any]:
    ticker = str(form.get("ticker") or "").strip()
    if not ticker:
        raise ProviderError("instrument number is required")
    capital_raw = form.get("capital") or config.get("capital", 1_000_000)
    try:
        capital = float(capital_raw)
    except (TypeError, ValueError):
        capital = float(config.get("capital", 1_000_000))
    return run_etf(
        ticker,
        fred_config=config.get("fred_config"),
        fred_snapshot=config.get("fred_snapshot"),
        api_key=os.environ.get("FRED_API_KEY"),
        price_provider=str(form.get("price_provider") or config.get("price_provider") or "sina"),
        price_csv=(str(form.get("price_csv") or "").strip() or config.get("price_csv")),
        start=(str(form.get("start") or "").strip() or None),
        end=(str(form.get("end") or "").strip() or None),
        name=(str(form.get("name") or "").strip() or None),
        sector=(str(form.get("sector") or "").strip() or None),
        benchmark=(str(form.get("benchmark") or "").strip() or None),
        capital=capital,
        with_trade=bool(config.get("with_trade", True)),
        report_dir=config.get("reports", "reports/web"),
        db_path=config.get("db", "data/ftea.db"),
        ledger_dir=config.get("ledger", "data/ledger"),
    )


def _recent(config: Mapping[str, Any]) -> list[dict[str, Any]]:
    connection = db_connect(config.get("db", "data/ftea.db"))
    try:
        return db_list_runs(connection, 10)
    finally:
        connection.close()


def _report(config: Mapping[str, Any], run_id: str) -> str | None:
    connection = db_connect(config.get("db", "data/ftea.db"))
    try:
        record = db_get_report(connection, run_id)
    finally:
        connection.close()
    return record["html"] if record else None


class _Handler(BaseHTTPRequestHandler):
    server_version = "FTEA/1.0"

    def __init__(self, *args: Any, config: Mapping[str, Any], **kwargs: Any) -> None:
        self.config = config
        super().__init__(*args, **kwargs)

    def _send(self, status: int, body: str | bytes, content_type: str = "text/html; charset=utf-8") -> None:
        payload = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._send(200, render_index(self.config, _recent(self.config)))
            return
        if path.startswith("/report/"):
            run_id = path.split("/report/", 1)[1]
            report = _report(self.config, run_id)
            if report is None:
                self._send(404, "report not found", "text/plain; charset=utf-8")
            else:
                self._send(200, report)
            return
        if path == "/runs":
            self._send(200, json.dumps(_recent(self.config), default=str), "application/json")
            return
        if path == "/health":
            self._send(200, json.dumps({"ok": True}), "application/json")
            return
        self._send(404, "not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path not in ("/run", "/api/run"):
            self._send(404, "not found", "text/plain; charset=utf-8")
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        content_type = self.headers.get("Content-Type", "")
        if "application/json" in content_type:
            try:
                form = json.loads(raw or "{}")
            except json.JSONDecodeError:
                self._send(400, json.dumps({"error": "invalid JSON"}), "application/json")
                return
        else:
            form = {key: values[0] for key, values in parse_qs(raw).items() if values}
        try:
            summary = _run_from_config(self.config, form)
        except ProviderError as exc:
            if path == "/api/run":
                self._send(400, json.dumps({"error": str(exc)}), "application/json")
            else:
                self._send(400, render_index(self.config, _recent(self.config), str(exc)))
            return
        except Exception as exc:  # keep the UI alive; log the message
            if path == "/api/run":
                self._send(500, json.dumps({"error": str(exc)}), "application/json")
            else:
                self._send(500, render_index(self.config, _recent(self.config), f"error: {exc}"))
            return
        if path == "/api/run":
            self._send(200, json.dumps(summary, indent=2, default=str), "application/json")
            return
        if summary.get("run_id"):
            self.send_response(303)
            self.send_header("Location", f"/report/{summary['run_id']}")
            self.end_headers()
        else:
            self._send(200, render_index(self.config, _recent(self.config), "run completed without a stored report"))

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[web] {self.address_string()} {fmt % args}")


def create_server(config: Mapping[str, Any], host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    handler = lambda *args, **kwargs: _Handler(*args, config=config, **kwargs)  # noqa: E731
    return ThreadingHTTPServer((host, port), handler)


def serve(config: Mapping[str, Any], host: str = "127.0.0.1", port: int = 8765) -> None:
    server = create_server(config, host, port)
    print(f"FTEA web UI: http://{host}:{server.server_address[1]}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()