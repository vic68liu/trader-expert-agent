---
description: Run the full daily market analysis workflow: dispatch global-macro, liquidity, bond, equity, technical, risk and auditor specialists, reconcile via the Investment Decision Engine, and produce a research report.
agent: investment-decision-engine
---

Run the daily market analysis on the provided data: $ARGUMENTS

Follow `workflows/daily-market-analysis.md`:

1. Validate the input against `schemas/market-snapshot.schema.json`. Missing values are `null`, never `0`.
2. Dispatch the specialist agents in parallel via the task tool: `macro`, `liquidity`, `bond`, `equity`, `technical`, `risk`, and `trading-system-auditor` (only if signals are present).
3. Apply the decision hierarchy: data gate → audit gate → risk veto → macro/liquidity regime → fundamentals/bonds → technical timing.
4. Reconcile conflicts explicitly — never average scores. Preserve uncertainty where evidence is insufficient.
5. Output the final decision conforming to `schemas/decision.schema.json`, then hand off to `report-generator` to write the report to `reports/`.
6. Remind the user that human approval is required; do not execute trades.

If the necessary data is missing or stale, return `INSUFFICIENT_DATA` rather than a confident recommendation.