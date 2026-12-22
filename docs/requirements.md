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
| FR-028 | Risk arithmetic must be internally consistent and transparent (quantity, notional, risk amount, utilization, entry/stop/stop distance). Assumed capital ⇒ `INSUFFICIENT_DATA`; missing portfolio history ⇒ restricted approval, not full approval. |
| FR-029 | Auditor performance failures (Sharpe ≤ 0, PF < 1, drawdown ≤ −25%) are `FAIL` regardless of trade count; <20 trades is statistical `INSUFFICIENT`; both are reported separately with statistical confidence. |
| FR-030 | Instrument identity is resolved from an instrument master before equity analysis. Unverified identity ⇒ no fundamental/ETF score and no recommendation. |
| FR-031 | Liquidity components expose current/previous/change/date/source/contribution/calculation status. A composite score may only use components with traceable observations; missing raw vs missing history vs missing calculation are distinct. |
| FR-032 | Critical validation issues (e.g. implausible GDP, unverified instrument, missing portfolio, failed audit) are exposed as `critical_issues` and cannot be overridden by a high average data-quality score; output `critical_validation_status` and `decision_eligibility`. |
| FR-033 | A deterministic Agent Quality Assurance (AQA) module verifies gate consistency, score arithmetic, risk arithmetic, report consistency and evidence/status integrity; `aqa` result is included and exposed via CLI. |
| FR-034 | Gate states are unambiguous (`risk_gate`: PASS/RESTRICTED/BLOCKED/INSUFFICIENT_DATA); output raw and coverage-adjusted scores, dimension coverage, comparability status and separate confidence dimensions. |
| FR-035 | `DTWEXBGS` is the **Nominal Broad U.S. Dollar Index**, not ICE DXY. Store it as `usd_broad_index` and label series/definition explicitly; do not call it DXY. |
| FR-036 | Risk budget is `capital × maximum_risk_per_trade`; utilization is `risk_amount / risk_budget`, computed independently by AQA. The trade's chosen risk may be lower but never exceed the maximum. |
| FR-037 | Bond spread fields must reconcile: `spread_change_bps = (current_spread − prior_spread) × 100`; bull/bear movement is verified from 2Y and 10Y changes, otherwise `UNVERIFIED`; confidence is evidence-based and capped. |
| FR-038 | Report evidence completeness separately from structural completeness; `critical_issues`/eligibility must block decisions even when the average quality score is high. |
| FR-039 | Liquidity components require current, previous, observation date and source; otherwise status is `INSUFFICIENT_DATA`. Percent changes alone do not establish full liquidity impact. |
| FR-040 | AQA independently validates business rules: risk budget/utilization, bond spread reconciliation, USD series identity, concentration unknowns, critical consistency and Markdown/JSON/report sync—not by reusing the agent's own intermediate results. |
| FR-041 | Unknown data is never reported as low risk: missing holdings/history ⇒ `unknown`, never `low`, `neutral` or `approved`. |
| FR-042 | Liquidity scoring uses only eligible components (OK status, observation date, source, current+previous, not stale). Below 50% weight coverage or <3 components ⇒ score null, regime unknown, `INSUFFICIENT_DATA`. |
| FR-043 | When `decision_eligibility` is BLOCKED, `candidate` is null with `candidate_status: NOT_AUTHORIZED`; the score remains diagnostic only and cannot authorize BUY/SELL or override gates. |
| FR-044 | AQA has three layers: technical validation, business validation and investment eligibility. A critical validation failure makes business AQA FAIL and overall FAIL; Markdown must contain every AQA check. |
| FR-045 | Bond movement classification requires prior 10Y and 2Y yields; otherwise `UNVERIFIED`. Report current/prior 2Y/10Y and spread change separately. |
| FR-046 | Technical analysis records price source, adjustment method, indicator parameters and score components; unknown adjustment caps confidence at 0.80. |
| FR-047 | Backtest audit records start/end dates, bars, costs, slippage, benchmark, in-sample/out-of-sample and walk-forward availability. |
| FR-048 | Reports expose data provenance (value/date/source/URL), accurate field names (`usd_broad_trend`), and separate execution vs analysis status for agents. |
| FR-049 | FRED `yoy` uses frequency-aware lookbacks (monthly 13, quarterly 5, weekly 53, daily 252). Quarterly GDP must not be computed from 13 quarters; otherwise the macro regime is invalid. |
| FR-050 | ETF profile enrichment: `fetch-profile --update-master` parses official name, AUM, management fee and tracked index from Eastmoney fund pages (null if unparseable). Onboarding accepts a confirmed `--portfolio` file; only the default book is marked assumed. |
| FR-051 | Every derived macro metric (GDP/CPI/Core PCE YoY) stores `source_series`, current/previous values, formula, periods and `VERIFIED` status; validation recomputes and flags missing/unverified derivations. |
| FR-052 | Unified data cutoff: snapshot/agent `as_of` equals the maximum observation cutoff; all data must be <= cutoff; daily spread beyond the freshness limit sets `timestamp_alignment_status=UNVERIFIED`. |
| FR-053 | Technical analysis of an instrument whose identity is not VERIFIED is `DIAGNOSTIC_ONLY` and excluded from the directional score; identity failure is critical. |
| FR-054 | Strict `investment_eligibility`: ELIGIBLE_FOR_HUMAN_REVIEW only when critical validation PASS, identity VERIFIED, audit PASS, risk APPROVED, data PASS and timestamp alignment VERIFIED; otherwise BLOCKED with explicit `investment_blockers`. Analytical candidate may remain but is ANALYTICAL_ONLY. |
| FR-055 | Liquidity coverage below 100% is `PARTIAL_VALID` / `CONDITIONAL`, not OK; components report absolute change and scale materiality (small absolute balances cannot be judged by percentage alone). |
| FR-056 | Auditor separates signal reproducibility, timestamp/lookahead validation, performance and statistical robustness with `failure_reasons`. Lookahead no longer implies signal calculation failure. |
| FR-057 | AQA validates input evidence and methods: macro derivation recomputation, data cutoff/alignment, instrument identity, technical raw-price evidence, liquidity coverage gate, auditor failure reasons and investment eligibility consistency. |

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
- v1.1 reliability release: production call 159659 is **WAIT** (score −0.191, data
  CONDITIONAL, risk **RESTRICTED**, audit CONDITIONAL_PASS/RESEARCH_ONLY, eligibility
  RESTRICTED). Critical issues: `MACRO_GDP_SERIES_IMPLAUSIBLE`,
  `EQUITY_EVIDENCE_INSUFFICIENT`; 159659 has 3 structured conflicts.
- Risk arithmetic is transparent (entry/stop/quantity/notional/risk/utilization);
  assumed capital ⇒ `INSUFFICIENT_DATA` (510300 example is BLOCKED for this reason).
- Audit separates performance FAIL from statistical INSUFFICIENT; 26-trade sample
  reference passes performance but remains RESEARCH_ONLY without out-of-sample data.
- Instrument identity comes from `config/instruments.json`; unverified identity means
  no fundamental/ETF score.
- Liquidity components expose current/previous/change/date/source/contribution/status;
  M2 with no history is `MISSING_HISTORY`, not "missing raw".
- Macro does not use implausible GDP in the regime score (regime provisional/unknown).
- Deterministic AQA validates gates, score and risk arithmetic and report consistency;
  both canonical runs return AQA PASS.
- 129 tests pass; `evaluate` 11/11; schemas OK.
- v1.2 independent validation: risk budget is `capital × max risk` (1% of ¥1M =
  ¥10,000) and utilization is independent (¥1,800 risk = 18%, not 100%); AQA recomputes
  it, reconciles the bond spread (current − prior = change; 54bps example), verifies the
  broad-USD series identity, requires unknown concentration when holdings/history are
  absent, and checks Markdown/JSON/report sync. DXY is renamed `usd_broad_index`
  (DTWEXBGS is not ICE DXY). 138 tests pass.
- v1.3 decision integrity: liquidity scoring excludes stale/incomplete components
  (USD broad is STALE; M2 MISSING_HISTORY; score from Fed/RRP/TGA only, coverage 65%);
  when critical validation fails, eligibility is BLOCKED, `candidate` is null
  (`NOT_AUTHORIZED`) and the score is diagnostic only. AQA is split into technical /
  business / investment-eligibility layers; critical failure makes AQA FAIL, and the
  Markdown/full HTML include every AQA check. 145 tests pass.
- Blocker resolution: FRED quarterly YoY fixed (GDP 2.29%, GDP critical cleared);
  `fetch-profile` filled verified 159659/510300 AUM and expense from Eastmoney;
  onboarding accepts a confirmed `--portfolio`. Both canonical runs are now
  **HOLD, eligibility RESTRICTED, AQA PASS** (PASS/PASS/ELIGIBLE), critical_issues
  empty, candidate authorized. 510300 equity score 0.2 (benchmark relative strength).
- v1.4 evidence validation: macro derivations are stored and recomputed (GDP/CPI/PCE);
  data cutoff is unified and timestamp alignment is checked; unverified identity makes
  technical diagnostic-only; liquidity partial coverage is PARTIAL_VALID/CONDITIONAL
  with absolute-scale materiality; auditor separates reproducibility, lookahead,
  performance and robustness; strict investment eligibility requires all gates PASS
  (audit PASS, risk APPROVED, data PASS, timestamp VERIFIED), so current canonical
  runs are HOLD but investment BLOCKED and AQA business FAIL on alignment. 157 tests.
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