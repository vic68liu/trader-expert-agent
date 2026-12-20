# FTEA Requirements (v1)

Source of truth for future changes. Derived from the design guideline and the
implementation/analysis work in this repository. Requirement IDs are stable; add new
IDs instead of renumbering.

## 1. Scope and safety

| ID | Requirement |
| --- | --- |
| FR-001 | Provide nine agents: Investment Decision Engine, Macro, Liquidity, Bond, Equity, Technical, Risk, Trading-System Auditor and Report Generator. |
| FR-019 | The system is decision-support only. It must never execute trades; every recommendation requires explicit human approval. |
| NFR-004 | Secrets only via environment variables. `.env`, licensed data, the SQLite DB and generated reports must not be committed. |

## 2. Data contracts and quality

| ID | Requirement |
| --- | --- |
| FR-002 | Use standardized contracts: `schemas/market-snapshot.schema.json` (input), `schemas/common-agent-output.schema.json` (agent output), `schemas/decision.schema.json` (final decision). |
| FR-002a | Missing values are `null`, never `0`. Every metric carries observation date, release date, source, unit and frequency. Do not present different observation dates as simultaneous. |
| FR-003 | Data-integrity gate checks completeness, staleness by frequency, future observations, zero placeholders and duplicates. Critical issues force `INSUFFICIENT_DATA`. |
| FR-018 | Never fabricate data. When a series is unavailable (e.g. gold spot), either leave it null or use a clearly documented proxy (e.g. FRED `NASDAQQGLDI`). |
| FR-016 | Configurable scoring weights/thresholds and risk/data limits (`config/scoring.json`, `config/risk.json`); deterministic fixtures can pin the clock with `FTEA_REFERENCE_NOW`. |

## 3. Analysis and decision

| ID | Requirement |
| --- | --- |
| FR-004 | Specialists analyze independently: macro regime, USD liquidity, yield curve/credit, equity fundamentals, multi-timeframe technicals, portfolio risk, signal/backtest audit. |
| FR-005 | Decision hierarchy: data gate → audit gate → risk veto → macro/liquidity regime → fundamentals/bonds → technical timing → final decision. |
| FR-005a | Never average agent scores. Conflicts are identified, evidenced and preserved or explicitly resolved. |
| FR-005b | If evidence is insufficient, return `WAIT`/`INSUFFICIENT_DATA`; if risk is dangerous, reduce risk. |
| FR-006 | Risk: position sizing, drawdown, VaR/ES, correlation, concentration, stress tests; hard-limit violations produce `REJECTED`/veto that cannot be overridden by positive scores. |
| FR-007 | Auditor: verify signals, recalculate indicators, run backtests, check look-ahead/survivorship/overfitting, costs/slippage, robustness; report PASS/CONDITIONAL/FAIL. |

## 4. Data acquisition

| ID | Requirement |
| --- | --- |
| FR-010 | Provider layer independent of agents: CSV/JSON metrics and OHLCV import; FRED (latest/change/yoy + ascending history); US Treasury TGA; Yahoo, Stooq, Eastmoney and optional AkShare prices. |
| FR-010a | `fetch-snapshot` builds one snapshot from FRED metrics + FRED history + prices. HTTP must fall back to `curl` when a public endpoint rejects Python's TLS client (e.g. Eastmoney). |
| FR-018a | Analysis of the 159659 case must use real data where available: FRED plus Eastmoney (886 bars). Known gaps (valuation, gold spot, actual portfolio) stay explicit. |
| FR-020 | One-command ETF onboarding: given a ticker, fetch shared FRED macro/liquidity + the instrument's prices (Eastmoney/AkShare/Sina/Yahoo/Stooq or local CSV), derive a reproducible `ma_crossover(20,50)` signal, size a default plan, run all agents, write the standard full HTML, save the run/report to SQLite by `run_date`, and record the ledger. |
| FR-021 | Local web UI/API (`serve`): enter an instrument number in a browser, run onboarding, redirect to the stored full HTML; expose `POST /api/run`, `GET /report/<run_id>`, `GET /runs`, `GET /health`. Bind `127.0.0.1` only; no authentication. |
| FR-022 | Multidimensional data quality: `DQ = .30C + .25F + .20S + .15K + .10T` (completeness, freshness, source, calculation validity, timestamp consistency). Expose all components; gate is `PASS` / `CONDITIONAL` / `FAIL`. Structural completeness alone must never imply usable data. |
| FR-023 | Directional model is five dimensions: macro 20%, liquidity 20%, bond 15%, equity 25%, technical 20%. Risk and Auditor are **gates**, not directional scores. Missing dimensions are excluded and weights renormalized; a bullish candidate is capped by missing equity evidence, CONDITIONAL data, non-PASS audit, or unresolved conflicts. |
| FR-024 | The Auditor separates signal reproducibility, backtest performance and robustness. Fewer than 20 trades is `INSUFFICIENT`; failed profitability/risk metrics is `FAIL`; overall cannot be `PASS` without sufficient evidence (RESEARCH_ONLY). |
| FR-025 | Risk sizing is cap-aware and transparent: report risk-based and cap-based quantities, binding constraint, risk-budget utilization and whether capital is assumed. Missing portfolio ⇒ `INSUFFICIENT_DATA`. Risk approval is authorization, never a bullish signal. |
| FR-026 | Technical conditions must be logically valid: no exit below an already-breached MA200, no pullback buy while the trend is bearish, and RSI oversold in a downtrend is not a buy. |
| FR-027 | Conflicts use a structured protocol: evidence for both sides, horizon check, causal analysis, conditions for each side, unresolved uncertainty and decision impact. No repeated generic resolution. |

## 5. Memory, evaluation and reporting

| ID | Requirement |
| --- | --- |
| FR-008 | Append-only recommendation ledger: recommendations and outcomes in separate JSONL files; evaluate open recommendations to market; performance summary (win rate, profit factor, returns, drawdown, Sharpe/Sortino, benchmark-relative); chronological backfill with no hindsight. |
| FR-009 | Evaluation harness with acceptance scenarios (valid/missing/stale data, conflicts, liquidity vs technical, bad signal, shock, insufficient evidence, risk veto, no hindsight, reproducibility); non-zero exit on failure. |
| FR-011 | Narrative layer: deterministic output plus external command/HTTP narrator; a guardrail rejects text that drops or contradicts the engine decision. |
| FR-012 | Reporting: Markdown research report, compact dashboard, and one self-contained professional HTML page with all output (summary, data quality, decision, snapshot, risk/audit, agent reports, ledger, raw JSON). |
| FR-012a | The same full HTML page can be generated by `analyze --full-html`, `dashboard`, `full-report`, `db save`, and scheduled cycles. |
| FR-013 | Persist to SQLite by date: snapshots, runs (`run_date`), per-agent reports, conflicts, opportunities, ledger records and the generated HTML report. Provide date queries, daily summary and HTML export. |
| FR-014 | Scheduler: each cycle writes Markdown + HTML, records the ledger and saves the run/report to the DB. |

## 6. Engineering

| ID | Requirement |
| --- | --- |
| FR-015 | CLI: `validate`, `analyze`, `demo`, `ledger`, `import`, `fetch-fred`, `fetch-tga`, `fetch-prices`, `fetch-snapshot`, `evaluate`, `dashboard`, `full-report`, `db`, `narrate`, `schedule`, `version`. |
| NFR-001 | Runtime is Python standard library only (>=3.10); AkShare and dev tooling are optional extras. |
| NFR-002 | Calculations are deterministic and reproducible; every material conclusion carries evidence. |
| NFR-003 | Contract changes update `schemas/`, tests and these requirements. Every new calculation or gate needs a unit test. |
| FR-017 | CI runs the unit suite, acceptance scenarios, demo and schema validation on Python 3.10–3.12. |

## 7. Current state (recorded 2026-12-20)

- Nine agents, deterministic engine, providers, ledger, evaluation, dashboard, full HTML,
  narrative guardrail, scheduler and SQLite persistence are implemented.
- 110 tests pass; `evaluate` reports 11/11; schema validation passes.
- Real 159659 snapshot: FRED + Eastmoney, 886 bars (2026-12-18), completeness 100% with a
  documented gold-index proxy; data gate PARTIAL due to release-lag staleness.
- Expert-audit response (v2 decision engine): production call is now **WAIT** (score
  −0.031, data **CONDITIONAL**, quality 0.938, risk OPEN, audit **CONDITIONAL_PASS /
  RESEARCH_ONLY**). Equity is excluded for missing valuation/ETF profile, so no new
  position is authorized. 3 structured conflicts are preserved.
- Risk sizing is cap-aware (risk-based vs cap-based, utilization, binding constraint);
  the illustrative ¥1M book is flagged as assumed when used.
- Audit reference signal `ma_crossover(20,50)`: 7 trades, so performance is
  INSUFFICIENT and the strategy is RESEARCH_ONLY (not PASS).
- Technical exits no longer reference an already-breached MA200; bearish trends do not
  offer pullback buys; RSI oversold in a downtrend is explicitly not a buy.
- Macro confidence is capped at 0.70 when country coverage is incomplete and GDP 8.04%
  is flagged as implausible pending series-definition checks.
- DB `data/ftea.db` holds runs for 2026-12-18, each with its stored HTML page.
- Local web UI (`python -m engine serve`) lets a user enter an instrument number and
  returns the same stored full page; example onboarded: 510300.

## 8. Known gaps / future changes

1. Real user portfolio and risk budget (the current book is illustrative).
2. ETF valuation/fundamentals (equity layer is neutral without them).
3. True gold spot series or an agreed proxy policy.
4. Fresher macro data / release-aware staleness limits.
5. Replace the reference MA signal with the source model's audited signal.
6. Larger out-of-sample backtest and walk-forward validation.
7. Packaging/release and deployment of the scheduler/dashboard.