---
name: ftea-engine
description: Use when running, testing, extending or debugging the Financial Trading Expert Agent Python engine — CLI commands `python -m engine analyze|validate|demo`, market snapshot data contracts, technical indicators, portfolio risk, backtesting, or the decision pipeline. Trigger on "run analysis", "run demo", "validate snapshot", "engineering the engine", "add an agent rule", "backtest".
---

# FTEA Engine

Deterministic Python implementation behind the FTEA agents. Standard library only.

## Run

```bash
python -m engine demo
python -m engine validate data/samples/market_snapshot_sample.json
python -m engine analyze <snapshot.json> --portfolio <portfolio.json> --trade <trade.json> --out reports/report.md --json reports/result.json
python -m unittest discover -s tests -v
python -m engine evaluate                # acceptance scenarios; exits non-zero on failure
python -m engine aqa --result reports/demo_result.json   # deterministic QA; non-zero on failure
python -m engine dashboard --result reports/demo_result.json --out reports/dashboard.html
python -m engine narrate --result reports/demo_result.json --prompt-only
python -m engine etf 510300 --name "沪深300ETF" --price-provider sina --out reports/510300_full.html
python -m engine serve --fred-snapshot data/inputs/159659_fred_prod.json   # http://127.0.0.1:8765/
python -m engine full-report --result reports/demo_result.json --snapshot data/samples/market_snapshot_sample.json --out reports/full.html
python -m engine analyze data/samples/market_snapshot_sample.json --db data/ftea.db --full-html reports/full.html
python -m engine db save --result reports/demo_result.json --snapshot data/samples/market_snapshot_sample.json --path data/ftea.db
python -m engine db list --date 2026-12-18 --path data/ftea.db
python -m engine db daily --path data/ftea.db
python -m engine db export <run_id> --out reports/from_db.html --path data/ftea.db
python -m engine schedule data/samples/market_snapshot_sample.json --iterations 1
python data/samples/generate_sample.py   # regenerate deterministic fixtures
```

## Modules

- `engine/contracts.py` — metric access, evidence, report envelope. Missing data is `None`, never `0`.
- `engine/validation.py` — data-integrity gate (missing/stale/future/zero/duplicates).
- `engine/indicators/technical.py` — SMA/EMA/RSI/MACD/ATR/Bollinger/OBV/support-resistance.
- `engine/portfolio/risk.py` — position sizing, drawdown, VaR/ES, correlation, stress tests.
- `engine/backtesting/` — metrics and long-only `ma_crossover` / `rsi_reversion` simulations.
- `engine/agents/` — rule-based macro, liquidity, bond, equity, technical, risk, auditor.
- `engine/scoring/decision.py` — gates, weights, conflicts, scenarios, final decision.
- `engine/ledger/` — append-only recommendation ledger + outcome evaluation.
- `engine/providers/` — CSV/JSON import, FRED, Treasury TGA, optional AkShare.
- `engine/evaluation/` — acceptance-scenario harness (correctness, gates, reproducibility).
- `engine/aqa/` — deterministic quality assurance (gate/score/risk/report consistency).
- `engine/narrative/` — guardrailed narrative (deterministic or external LLM).
- `engine/reporting/dashboard.py` — static HTML dashboard.
- `engine/reporting/full.py` — one self-contained HTML with every run output.
- `engine/store/` — SQLite persistence (runs, agent reports, snapshots, ledger).
- `engine/orchestration/scheduler.py` — scheduled cycles (report + ledger).
- `engine/orchestration/pipeline.py` — runs all agents then the decision engine; renders a report.
- `engine/cli.py` — `validate`, `analyze`, `demo`, `ledger`, `import`, `fetch-fred`, `fetch-tga`, `evaluate`, `dashboard`, `narrate`, `schedule`, `version`.

## Data

```bash
python -m engine import metrics.csv --price SPY=spy.csv --out snapshot.json
python -m engine fetch-fred --config config/fred.example.json --out snapshot.json   # needs FRED_API_KEY
python -m engine fetch-tga --out tga.json
python -m engine fetch-prices --provider akshare --ticker 159659 --out prices.json
python -m engine fetch-snapshot --fred-config config/fred.example.json --price-provider akshare --ticker 159659 --out snapshot.json
python scripts/validate_schemas.py
```

`fetch-snapshot` combines FRED metrics, FRED `history` arrays and price history in one
snapshot. AkShare is optional: `pip install -e ".[akshare]"`.

## Ledger

```bash
python -m engine ledger record <snapshot> [--portfolio ...] [--trade ...]
python -m engine ledger evaluate --snapshot <snapshot> --ledger data/ledger
python -m engine ledger performance --ledger data/ledger
python -m engine ledger backfill --snapshot-dir archive/ --ledger data/ledger
```

Recommendations are immutable; outcomes go in a separate append-only file. Backfill
processes snapshots chronologically and evaluates before recording, so there is no
hindsight.

## Requirements

Requirement IDs and change rules live in `docs/requirements.md` and
`docs/traceability.md`; agent prompts repeat their relevant IDs.

## Rules when extending

- Keep agents independent; never let one agent read another's conclusion.
- Preserve the decision hierarchy: data gate → audit gate → risk veto → regime → fundamentals → technical.
- Risk veto must never be overridden by positive scores.
- Add a unit test under `tests/` for every new calculation or gate.
- Update `schemas/*.schema.json` when the input/output contract changes.