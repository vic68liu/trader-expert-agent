# Financial Trading Expert Agent (FTEA)

A multi-agent, evidence-driven trading research and decision-support system, generated from `expert-generate-guideline.txt` and `expert-generate-second.txt`.

It is **data-driven, not conversation-driven**: you provide standardized financial data, the specialist agents analyze their domains independently, and the Investment Decision Engine reconciles conflicts into a single risk-adjusted recommendation. It never executes trades — every decision requires human approval.

## Agents

Nine opencode agents live in `.opencode/agent/`:

| Agent | Mode | Responsibility |
| --- | --- | --- |
| `investment-decision-engine` | primary | Orchestrates specialists, resolves conflicts, enforces gates, final decision |
| `macro` | subagent | GDP, CPI/PCE, employment, Fed/ECB/BOJ/PBOC, fiscal, geopolitics |
| `liquidity` | subagent | USD liquidity, Fed balance sheet, TGA, RRP, M2, DXY, capital flows |
| `bond` | subagent | Yield curves, real yields, breakevens, duration, credit spreads |
| `equity` | subagent | Financial statements, valuation, sectors, stocks, ETFs |
| `technical` | subagent | Trend, momentum, volatility, volume, support/resistance, timing |
| `risk` | subagent | Exposure, drawdown, VaR/ES, stress tests, sizing — **veto authority** |
| `trading-system-auditor` | subagent | Signal verification, backtest/bias/overfitting audit |
| `report-generator` | subagent | Converts the decision into a professional research report |

## Data contracts

- `schemas/market-snapshot.schema.json` — provider-neutral input. Missing values are `null`, never `0`.
- `schemas/common-agent-output.schema.json` — shared output envelope every specialist extends.
- `schemas/decision.schema.json` — final decision from the Investment Decision Engine.

## Usage — agent mode

Run opencode from this directory so `.opencode/` is the project config scope:

```bash
cd trader-expert-agent
opencode
```

Then ask the primary agent, e.g.:

- "Run today's market analysis on the attached snapshot."
- "Audit this trading signal and tell me whether it is reproducible."
- "Size this trade given my portfolio and risk limits."
- "Write the investment research report for this decision."

Or use the bundled command:

```
/daily-analysis @snapshot.json
```

## Usage — engine mode

A deterministic Python engine (standard library only, Python >= 3.10) implements the
calculations and gates so the pipeline runs without an LLM:

```bash
python -m engine demo
python -m engine validate data/samples/market_snapshot_sample.json
python -m engine analyze data/samples/market_snapshot_sample.json \
    --portfolio data/samples/portfolio_sample.json \
    --trade data/samples/proposed_trade_sample.json \
    --out reports/daily.md --json reports/daily.json
python -m unittest discover -s tests -v
```

`demo` regenerates `reports/demo_report.md` from the bundled sample.

### Recommendation ledger

Recommendations are written **before** the market moves and are never rewritten;
outcomes are appended to a separate file. Performance can then be evaluated
without hindsight bias.

```bash
# record the recommendations from an analysis (append-only JSONL)
python -m engine ledger record data/samples/market_snapshot_sample.json \
    --portfolio data/samples/portfolio_sample.json \
    --trade data/samples/proposed_trade_sample.json \
    --ledger data/ledger

# mark open recommendations to market using a snapshot or a {ticker: price} JSON
python -m engine ledger evaluate --snapshot data/samples/market_snapshot_sample.json --ledger data/ledger
python -m engine ledger evaluate --prices prices.json --ledger data/ledger

# inspect and score
python -m engine ledger list --ledger data/ledger
python -m engine ledger performance --ledger data/ledger

# replay archived snapshots chronologically (no hindsight)
python -m engine ledger backfill --snapshot-dir archive/ --ledger data/ledger
```

`performance` reports win rate, profit factor, average/total return, max drawdown,
Sharpe, Sortino and benchmark-relative return. Trade-level Sharpe/Sortino are
explicitly marked approximate.

### Data providers

Connectors are independent of the agents and all emit the standardized snapshot.

```bash
# Long-format metrics CSV (field,value,date,source,unit,frequency) + price CSVs
python -m engine import metrics.csv --price SPY=spy.csv --out snapshot.json

# FRED live data (requires FRED_API_KEY; see config/fred.example.json)
set FRED_API_KEY=...            # PowerShell: $env:FRED_API_KEY="..."
python -m engine fetch-fred --config config/fred.example.json --out snapshot.json

# US Treasury General Account (no key required)
python -m engine fetch-tga --out tga.json

# Price history from a market provider (Yahoo, Stooq or AkShare)
python -m engine fetch-prices --provider yahoo --ticker SPY --ticker QQQ --out prices.json
python -m engine fetch-prices --provider stooq --ticker spy.us --out prices.json
python -m engine fetch-prices --provider akshare --ticker 159659 --start 20230425 --out prices.json
python -m engine fetch-prices --provider eastmoney --ticker 159659 --start 20230425 --out prices.json

# One command: FRED metrics + FRED history + prices
python -m engine fetch-snapshot --fred-config config/fred.example.json \
    --price-provider akshare --ticker 159659 --start 20230425 --end 20261218 \
    --out snapshot.json
```

`config/fred.example.json` already requests CPI/GDP/unemployment/Fed/2Y/10Y/30Y,
HY credit spread, breakeven, VIX, DXY, USDCNY, M2 and oil, plus `history` series
(Fed balance sheet, TGA, RRP, DXY, 10Y) that populate `data.<section>.history`.

- `engine/providers/csv_json.py` — long-format metrics and OHLCV price CSVs.
- `engine/providers/fred.py` — `latest` / `change` / `yoy` transforms.
- `engine/providers/treasury.py` — Fiscal Data TGA balance.
- `engine/providers/market.py` — Yahoo Finance, Stooq and Eastmoney price history.
- `engine/providers/akshare.py` — China ETF/A-share prices (`pip install -e ".[akshare]"`).
- `engine/providers/http.py` — stdlib HTTP with a `curl` fallback for endpoints that
  close Python's default TLS connection (e.g. Eastmoney).
- `engine/providers/builder.py` — merges metrics and price history into a snapshot.

Provider network calls are injectable (`fetcher=`), so the connectors are unit-tested
without network access.

### Agent evaluation

```bash
python -m engine evaluate
python -m engine aqa --result reports/run.json
python -m engine evaluate --scenario bad_signal_detected --json
```

Scenarios mirror the guideline's acceptance tests: valid data, missing macro, stale
data, preserved conflicts, deteriorating liquidity vetoing a technical trend, an
incorrect trading signal, a market shock, insufficient evidence, a risk veto, no
hindsight in the ledger, and reproducibility. The command exits non-zero if any
scenario fails.

### Dashboard, narrative and scheduling

```bash
# static HTML dashboard (also via: analyze ... --dashboard reports/dashboard.html)
python -m engine dashboard --result reports/demo_result.json --out reports/dashboard.html

# guardrailed narrative (deterministic, or feed the prompt to an LLM)
python -m engine narrate --result reports/demo_result.json --out reports/narrative.md
python -m engine narrate --result reports/demo_result.json --prompt-only
python -m engine narrate --result reports/demo_result.json --narrator-cmd "my-llm-cli"
python -m engine narrate --result reports/demo_result.json --llm-url https://api.example/v1/chat/completions --llm-model my-model

# run scheduled cycles: writes a report + ledger entries each cycle
python -m engine schedule data/samples/market_snapshot_sample.json \
    --portfolio data/samples/portfolio_sample.json \
    --ledger data/ledger --reports reports/scheduled \
    --interval 3600 --iterations 1 --evaluate
```

The narrative guardrail rejects any text that drops or contradicts the engine
decision, so an LLM can write prose but cannot change the recommendation. External
narrators are configured with `--narrator-cmd` / `--llm-url` or the `FTEA_*`
environment variables.

### Web UI — enter an instrument number

```bash
# local, no API key if a pre-fetched FRED snapshot is supplied
python -m engine serve --fred-snapshot data/inputs/159659_fred_prod.json
# open http://127.0.0.1:8765/
```

Type an ETF number (e.g. `510300`), optional name/benchmark, and submit. The server
runs the full onboarding, stores the run/report by date and redirects to the stored
full HTML page. Endpoints: `POST /api/run`, `GET /report/<run_id>`, `GET /runs`,
`GET /health`. The server binds `127.0.0.1` only and has no authentication; do not
expose it publicly.

### Onboard a new ETF

Given a ticker, one command fetches shared FRED macro/liquidity, the instrument's
prices, derives a reproducible signal, runs all agents, writes the standard full HTML,
saves the run/report to the DB by date and records the ledger:

```bash
# live (China ETF via Sina; can use eastmoney/akshare/yahoo/stooq)
python -m engine etf 510300 --name "沪深300ETF" --sector broad_market \
    --benchmark 510050 --price-provider sina --start 20230101 \
    --out reports/510300_full.html

# offline/deterministic (pre-fetched FRED snapshot + local OHLCV CSV)
python -m engine etf 159659 --fred-snapshot data/inputs/159659_fred_prod.json \
    --price-csv data/inputs/159659_prices.csv --out reports/159659_full.html
```

Outputs: Markdown + JSON + full HTML in `reports/etf/`, a `RUN-…` row and stored HTML
in `data/ftea.db`, and a ledger record. `--no-trade` skips the default sizing plan;
`--capital` sets the illustrative book size.

### Quality assurance

```bash
python -m engine aqa --result reports/run.json
```

AQA deterministically validates three layers: technical (schema/arithmetic/report sync),
business (gates, liquidity eligibility, risk budget, bond spread, USD identity, audit)
and investment eligibility (critical issues, candidate null when blocked). A critical
validation failure makes AQA FAIL. It never asks another LLM to judge correctness.

### Full report and database

Every run can produce the **same self-contained HTML page**, and the page and all data
are stored in SQLite keyed by `run_date`.

```bash
# one self-contained HTML with every agent report, the snapshot, ledger and raw JSON
python -m engine full-report --result reports/run.json --snapshot snapshot.json \
    --ledger data/ledger --out reports/run_full.html

# analyze also writes the same page and persists everything
python -m engine analyze snapshot.json --db data/ftea.db --full-html reports/run_full.html

# db save generates + stores the HTML report automatically (optional --html-out)
python -m engine db save --result reports/run.json --snapshot snapshot.json \
    --ledger data/ledger --path data/ftea.db --html-out reports/run_full.html

# date-based queries and report export
python -m engine db list --date 2026-12-18 --path data/ftea.db
python -m engine db daily --path data/ftea.db
python -m engine db export <run_id> --out reports/from_db.html --path data/ftea.db
```

`dashboard` now writes the same full report page. Scheduled cycles also write the HTML
and save the run/report to the database by default (`--html-dir`, `--db`).

The schema stores snapshots, runs (with `run_date`), per-agent reports, conflicts,
opportunities, ledger records and the generated HTML report, each with queryable
summary columns plus the full JSON/HTML payload.

### CI

`.github/workflows/ci.yml` runs, on Python 3.10–3.12: the unit suite, the acceptance
scenarios, the demo pipeline, and `scripts/validate_schemas.py` (which validates the
sample snapshot, the decision and every agent report against the JSON schemas).

### Engine layout

| Path | Purpose |
| --- | --- |
| `engine/contracts.py` | Metric access, evidence, common report envelope |
| `engine/validation.py` | Data-integrity gate (missing, stale, future, zero, duplicates) |
| `engine/indicators/` | SMA, EMA, RSI, MACD, ATR, Bollinger, OBV, support/resistance |
| `engine/portfolio/` | Position sizing, drawdown, VaR/ES, correlation, stress tests |
| `engine/backtesting/` | Performance metrics and long-only strategy simulations |
| `engine/agents/` | Rule-based macro, liquidity, bond, equity, technical, risk, auditor |
| `engine/scoring/` | Decision hierarchy, weights, conflicts, scenarios |
| `engine/orchestration/` | End-to-end pipeline |
| `engine/reporting/` | Markdown research report |
| `engine/ledger/` | Append-only recommendation ledger, outcome evaluation and backfill |
| `engine/providers/` | CSV/JSON, FRED, Treasury TGA, Yahoo/Stooq, optional AkShare |
| `engine/evaluation/` | Acceptance-scenario harness (correctness, gates, reproducibility) |
| `engine/aqa/` | Deterministic Agent Quality Assurance (gates, arithmetic, report) |
| `engine/narrative/` | Guardrailed narrative (deterministic or external LLM) |
| `engine/reporting/dashboard.py` | Static HTML monitoring dashboard |
| `engine/reporting/full.py` | One self-contained HTML with every run output |
| `engine/store/` | SQLite persistence for runs, reports, snapshots and ledger |
| `engine/orchestration/scheduler.py` | Scheduled analysis cycles |
| `engine/onboarding/` | One-command ETF onboarding (data → agents → HTML → DB → ledger) |
| `engine/web.py` | Local web UI/API to enter an instrument number |
| `engine/cli.py` | `validate`, `analyze`, `etf`, `serve`, `demo`, `ledger`, `import`, `fetch-*`, `evaluate`, `aqa`, `dashboard`, `full-report`, `db`, `narrate`, `schedule`, `version` |
| `config/` | Scoring weights/thresholds and risk/data limits |
| `data/samples/` | Deterministic fixtures + `generate_sample.py` |
| `scripts/validate_schemas.py` | Schema + pipeline validation for CI |
| `tests/` | 90+ unit, integration and acceptance tests |

The agent prompts and the engine share the same contracts in `schemas/`; the engine is
the deterministic floor, and the agents provide reasoning and narrative on top.

## Orchestration

See `workflows/daily-market-analysis.md` for the full 12-step execution sequence. In short:

```
data ingestion → validation → (macro‖liquidity‖bond‖equity‖technical‖risk‖auditor)
→ decision engine → report → human review
```

## Status / roadmap

Delivered:

- Nine opencode agents (prompt layer) + skill + orchestration docs.
- Data contracts (`schemas/`) shared by agents and engine.
- Working Python engine: validation, indicators, portfolio risk, backtesting, rule-based specialists, decision engine, reporting, CLI.
- Provider connectors (CSV/JSON, FRED, US Treasury TGA, Yahoo Finance, Stooq, optional AkShare).
- Append-only recommendation ledger, performance evaluation and chronological backfill.
- Acceptance-scenario evaluation harness.
- HTML dashboard, guardrailed narrative (deterministic or external LLM) and scheduled cycles.
- Deterministic sample data, a 92-test suite and GitHub Actions CI.

Possible next steps:

1. More provider coverage (exchange calendars, FX/crypto) behind the same interface.
2. CI caching and a packaged release.
3. Live deployment of the scheduler and dashboard to a small host.

## Safety

Decision-support only. No trade execution. Human approval is mandatory before any action.