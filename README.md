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

## Usage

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

## Orchestration

See `workflows/daily-market-analysis.md` for the full 12-step execution sequence. In short:

```
data ingestion → validation → (macro‖liquidity‖bond‖equity‖technical‖risk‖auditor)
→ decision engine → report → human review
```

## Status / roadmap

This repository currently delivers the **agent definitions, data contracts and orchestration docs** (the prompt layer). Recommended next milestones:

1. Python engine: indicator/scoring/portfolio/backtesting/validation modules.
2. Provider connectors (FRED, US Treasury, AkShare, market-data APIs) kept independent of agents.
3. Recommendation ledger + performance evaluation (win rate, profit factor, Sharpe, Sortino, drawdown).
4. Automated reports and a monitoring dashboard.
5. An agent evaluation framework checking correctness, reproducibility and risk-control bypass resistance.

## Safety

Decision-support only. No trade execution. Human approval is mandatory before any action.