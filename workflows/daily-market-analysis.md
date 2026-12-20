# Workflow — Daily Market Analysis

Orchestration owned by the `investment-decision-engine` (primary agent).

## Execution sequence

| Step | Component | Action |
| --- | --- | --- |
| 1 | Data ingestion | Collect data into `schemas/market-snapshot.schema.json` |
| 2 | Data validation | Check completeness, freshness, time zones, calendars, frequency, units, duplicates, adjusted prices, publication vs observation time |
| 3 | Macro Agent | Economic conditions → regime |
| 4 | Liquidity Agent | Liquidity → risk-on/risk-off |
| 5 | Bond Agent | Fixed income → yield/duration/credit outlook |
| 6 | Equity Agent | Stocks/ETFs/sectors → valuation & opportunities |
| 7 | Technical Agent | Price action → entry/exit conditions |
| 8 | Risk Agent | Exposure, drawdown, sizing, stress tests → approve/reject/veto |
| 9 | Auditor | Verify signals and strategies (when signals supplied) |
| 10 | Decision Engine | Reconcile findings, resolve conflicts, apply gates, decide |
| 11 | Report Agent | Produce the research report in `reports/` |
| 12 | Human review | Approve or reject any proposed action |

Steps 3–9 can run **in parallel** once their required data is available. The Decision Engine waits for required reports or explicitly marks unavailable agents as `insufficient_data`.

```mermaid
flowchart TD
    A[Data ingestion] --> B[Data validation]
    B --> C1[Macro]
    B --> C2[Liquidity]
    B --> C3[Bond]
    B --> C4[Equity]
    B --> C5[Technical]
    B --> C6[Risk]
    B --> C7[Auditor]
    C1 --> D[Investment Decision Engine]
    C2 --> D
    C3 --> D
    C4 --> D
    C5 --> D
    C6 --> D
    C7 --> D
    D --> E[Report Generator]
    E --> F[Human review]
```

## Decision gates

1. **Data integrity** — `data_gate = FAIL` when data is invalid or materially stale → `INSUFFICIENT_DATA`.
2. **Audit validity** — unverified signals cannot be treated as validated.
3. **Risk veto** — `risk_gate = VETO` cannot be overridden by any positive score.
4. Regime → fundamentals/bonds → technical timing → final decision.

## Conflict handling

Do **not** average scores. For each conflict: identify the disagreement, gather evidence, assess quality/freshness, check for timeframe mismatch, evaluate the economic mechanism, state when each agent would be right, then resolve or explicitly preserve uncertainty.

## Acceptance scenarios

Validate the workflow against the guideline's cases: all data valid; missing macro data; stale market data; bonds vs equities conflict; technical BUY with deteriorating liquidity; a wrong trading-system signal; a sudden shock; a legitimate WAIT; excessive portfolio risk; and hindsight-free evaluation of past recommendations.