# AGENTS.md

Working agreement for AI agents in this repository (the Financial Trading Expert Agent, FTEA).

## Requirements source of truth

- `docs/requirements.md` — numbered FR/NFR requirements and current state.
- `docs/traceability.md` — requirement → implementation → tests/artifacts.
- Every agent prompt (`.opencode/agent/*.md`) repeats the requirement IDs relevant to
  that agent under a **Requirements** section.

For any behaviour change: add/update the requirement ID, update code + tests + the
traceability table and the affected agent prompt. Never renumber existing IDs.

## Architecture

Specialist agents analyze **independently**. The Investment Decision Engine (`investment-decision-engine`) reconciles their findings and owns the final recommendation. Never average agent scores; never let the Decision Engine copy a specialist's conclusion uncritically.

| Agent | Mode | Role |
| --- | --- | --- |
| `investment-decision-engine` | primary | Central investment committee; final BUY/SELL/HOLD/WAIT |
| `macro` | subagent | Economic cycle, inflation, central banks, geopolitics |
| `liquidity` | subagent | USD liquidity, DXY, TGA, RRP, capital flows |
| `bond` | subagent | Yields, curves, duration, credit spreads |
| `equity` | subagent | Stocks, ETFs, sectors, valuation |
| `technical` | subagent | Trend, momentum, volatility, entry/exit timing |
| `risk` | subagent | Exposure, drawdown, sizing, stress tests; **veto power** |
| `trading-system-auditor` | subagent | Signal verification, backtest/bias audit |
| `report-generator` | subagent | Presentation only; writes `reports/**` |

## Engineering standards

1. **Standardized data contracts** — all inputs use `schemas/market-snapshot.schema.json`; all agent outputs extend `schemas/common-agent-output.schema.json`; the final decision uses `schemas/decision.schema.json`.
2. **Evidence traceability** — every material conclusion references its data, source, observation date and calculation.
3. **Independent analysis** — a specialist must not copy another specialist's conclusion.
4. **Risk veto** — the Risk Agent can reject a trade regardless of other agents' opinions.
5. **Historical tracking** — record every decision *before* subsequent market movement; never rewrite past recommendations.

## Data rules

- Missing data is `null`, **never** `0`.
- Every observation carries observation date, release date, source, unit and frequency.
- Distinguish historical observations from forecasts, and correlation from causation.
- Do not present data from different observation dates as if they were simultaneous.

## Decision hierarchy

1. Data-integrity gate
2. Trading-system audit gate
3. Risk veto gate
4. Macro and liquidity regime
5. Fundamental and bond assessment
6. Technical timing
7. Final decision

When evidence is insufficient → `WAIT` / `INSUFFICIENT_DATA`. When risk is dangerous → reduce risk.

## Engine implementation

The deterministic Python engine (stdlib only) implements the agents' math and gates:

- `engine/validation.py` — data-integrity gate.
- `engine/indicators/`, `engine/portfolio/`, `engine/backtesting/` — indicators, risk math, metrics.
- `engine/agents/` — rule-based macro, liquidity, bond, equity, technical, risk, auditor.
- `engine/scoring/decision.py` — decision hierarchy, weights, conflicts, scenarios.
- `engine/ledger/` — append-only recommendation ledger + outcome evaluation.
- `engine/providers/` — CSV/JSON, FRED, Treasury TGA, Yahoo/Stooq, optional AkShare.
- `engine/evaluation/` — acceptance-scenario harness for correctness and safety.
- `engine/aqa/` — deterministic Agent Quality Assurance (gates, arithmetic, report consistency).
- `engine/narrative/` — guardrailed narrative; external narrators cannot change the decision.
- `engine/reporting/dashboard.py` — static HTML dashboard.
- `engine/reporting/full.py` — single HTML with every run output.
- `engine/store/` — SQLite persistence for runs, reports, snapshots and ledger.
- `engine/orchestration/scheduler.py` — scheduled analysis cycles.
- `engine/orchestration/pipeline.py` + `engine/cli.py` — end-to-end run.

Commands:

```bash
python -m engine demo
python -m engine validate data/samples/market_snapshot_sample.json
python -m engine analyze <snapshot> --portfolio <portfolio> --trade <trade> --out reports/report.md
python -m engine ledger record <snapshot> --portfolio <portfolio> [--trade <trade>]
python -m engine ledger evaluate --snapshot <snapshot> --ledger data/ledger
python -m engine ledger performance --ledger data/ledger
python -m engine ledger backfill --snapshot-dir archive/ --ledger data/ledger
python -m engine import metrics.csv --price SPY=spy.csv --out snapshot.json
python -m engine fetch-fred --config config/fred.example.json --out snapshot.json
python -m engine fetch-tga --out tga.json
python -m engine fetch-prices --provider akshare --ticker 159659 --out prices.json
python -m engine fetch-snapshot --fred-config config/fred.example.json --price-provider akshare --ticker 159659 --out snapshot.json
python -m engine evaluate
python -m engine aqa --result <result.json>
python -m engine dashboard --result reports/demo_result.json --out reports/dashboard.html
python -m engine narrate --result reports/demo_result.json --out reports/narrative.md
python -m engine schedule <snapshot> --portfolio <portfolio> --iterations 1
python -m engine etf 510300 --name "沪深300ETF" --price-provider sina --out reports/510300_full.html
python -m engine serve --fred-snapshot data/inputs/159659_fred_prod.json   # http://127.0.0.1:8765/
python -m engine full-report --result <result.json> --snapshot <snapshot> --out reports/full.html
python -m engine analyze <snapshot> --db data/ftea.db --full-html reports/full.html
python -m engine db save --result <result.json> --snapshot <snapshot> --path data/ftea.db
python -m engine db list --date 2026-12-18 --path data/ftea.db
python -m engine db daily --path data/ftea.db
python -m engine db export <run_id> --out reports/from_db.html --path data/ftea.db
python -m unittest discover -s tests -v
python scripts/validate_schemas.py
```

CI (`.github/workflows/ci.yml`) runs the tests, `evaluate`, `demo` and schema
validation on Python 3.10–3.12 with `FTEA_REFERENCE_NOW` pinned for deterministic
fixtures.

The narrative guardrail must remain intact: an external narrator may never override
or omit the engine decision.

The `evaluate` harness must pass all acceptance scenarios before merging changes to
gates, risk rules or the decision hierarchy.

Live FRED access requires `FRED_API_KEY`. Never commit keys; `.env` is gitignored.

Any new calculation or gate requires a unit test. Contract changes require a matching `schemas/*.schema.json` update.

## Safety

This system is decision-support only. It must never execute transactions. Every recommendation requires explicit human approval.

## File ownership

- `.opencode/agent/` — agent prompts (this repo's source of truth for behaviour).
- `.opencode/skill/ftea-engine/` — engine usage skill.
- `docs/requirements.md`, `docs/traceability.md` — requirement record and mapping.
- `engine/`, `tests/`, `config/` — deterministic implementation.
- `data/ledger/` — append-only recommendation/outcome JSONL (gitignored).
- `schemas/` — JSON data contracts.
- `workflows/` — orchestration documentation.
- `reports/` — generated research reports (gitignored output).
- `data/samples/` — committed deterministic fixtures; other `data/` inputs are gitignored and must never contain secrets or licensed data.