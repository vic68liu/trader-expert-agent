# FTEA Traceability

Maps requirements (`docs/requirements.md`) to implementation, tests and artifacts.

| Requirement | Implementation | Tests / artifacts |
| --- | --- | --- |
| FR-001 | `.opencode/agent/*.md` (9 agents) | agent prompts; `workflows/daily-market-analysis.md` |
| FR-002 | `engine/contracts.py`, `schemas/*.schema.json` | `scripts/validate_schemas.py`, `tests/test_providers.py` |
| FR-002a | metric access/provenance in `engine/contracts.py` | validation and provider tests |
| FR-003 | `engine/validation.py` | `tests/test_validation.py`, `tests/test_evaluation.py` |
| FR-004 | `engine/agents/*.py` | `tests/test_auditor.py`, `tests/test_pipeline.py` |
| FR-005 | `engine/scoring/decision.py` | `tests/test_decision.py`, `tests/test_evaluation.py` |
| FR-006 | `engine/portfolio/risk.py`, `engine/agents/risk.py` | `tests/test_risk.py`, `tests/test_pipeline.py` |
| FR-007 | `engine/agents/auditor.py`, `engine/backtesting/*` | `tests/test_metrics.py`, `tests/test_auditor.py` |
| FR-008 | `engine/ledger/*` | `tests/test_ledger.py`, `tests/test_backfill.py` |
| FR-009 | `engine/evaluation/harness.py`, `engine/cli.py evaluate` | `tests/test_evaluation.py` |
| FR-010 | `engine/providers/*` | `tests/test_providers.py`, `tests/test_market_providers.py` |
| FR-011 | `engine/narrative/*` | `tests/test_narrative.py`, `tests/test_llm.py` |
| FR-012 | `engine/reporting/{report,dashboard,full}.py` | `tests/test_dashboard.py`, `tests/test_full_report.py` |
| FR-013 | `engine/store/sqlite.py`, `engine/cli.py db` | `tests/test_store.py` |
| FR-014 | `engine/orchestration/scheduler.py` | `tests/test_scheduler.py` |
| FR-015 | `engine/cli.py` | CLI smoke via `python -m engine --help` |
| FR-016 | `engine/config.py`, `config/*.json` | config defaults used across tests |
| FR-017 | `.github/workflows/ci.yml`, `scripts/validate_schemas.py` | CI run |
| FR-018 | `engine/providers/*`, `config/fred.example.json` | provider tests; real 159659 snapshot |
| FR-020 | `engine/onboarding/etf.py`, `engine/cli.py etf` | `tests/test_onboarding.py`; live 510300 run |
| FR-021 | `engine/web.py`, `engine/cli.py serve` | `tests/test_web.py`; local server |
| FR-022 | `engine/validation.py` | `tests/test_validation.py`, `tests/test_acceptance_logic.py` |
| FR-023 | `engine/scoring/decision.py`, `engine/config.py` | `tests/test_decision.py`, `tests/test_acceptance_logic.py` |
| FR-024 | `engine/agents/auditor.py` | `tests/test_auditor.py`, `tests/test_acceptance_logic.py` |
| FR-025 | `engine/agents/risk.py` | `tests/test_risk.py`, `tests/test_pipeline.py` |
| FR-026 | `engine/agents/technical.py` | `tests/test_acceptance_logic.py` |
| FR-027 | `engine/scoring/decision.py` | `tests/test_decision.py`, `tests/test_evaluation.py` |
| FR-028 | `engine/agents/risk.py`, `engine/aqa/aqa.py` | `tests/test_aqa.py`, `tests/test_risk.py` |
| FR-029 | `engine/agents/auditor.py` | `tests/test_auditor.py`, `tests/test_acceptance_logic.py` |
| FR-030 | `engine/instruments.py`, `config/instruments.json`, `engine/agents/equity.py` | `tests/test_acceptance_logic.py`, `tests/test_onboarding.py` |
| FR-031 | `engine/agents/liquidity.py` | `tests/test_acceptance_logic.py` |
| FR-032 | `engine/scoring/decision.py`, `engine/validation.py` | `tests/test_acceptance_logic.py` |
| FR-033 | `engine/aqa/aqa.py`, `engine/orchestration/pipeline.py` | `tests/test_aqa.py` |
| FR-034 | `engine/scoring/decision.py`, `schemas/decision.schema.json` | `tests/test_decision.py` |
| FR-035 | `engine/agents/liquidity.py`, `config/fred.example.json` | `tests/test_v12_reliability.py` |
| FR-036 | `engine/agents/risk.py`, `engine/aqa/aqa.py` | `tests/test_v12_reliability.py`, `tests/test_aqa.py` |
| FR-037 | `engine/agents/bond.py` | `tests/test_v12_reliability.py` |
| FR-038 | `engine/validation.py`, `engine/scoring/decision.py` | `tests/test_v12_reliability.py` |
| FR-039 | `engine/agents/liquidity.py` | `tests/test_v12_reliability.py` |
| FR-040 | `engine/aqa/aqa.py` | `tests/test_aqa.py`, `tests/test_v12_reliability.py` |
| FR-041 | `engine/agents/risk.py` | `tests/test_v12_reliability.py` |
| FR-042 | `engine/agents/liquidity.py` | `tests/test_v13_integrity.py` |
| FR-043 | `engine/scoring/decision.py` | `tests/test_v13_integrity.py` |
| FR-044 | `engine/aqa/aqa.py` | `tests/test_v13_integrity.py` |
| FR-045 | `engine/agents/bond.py` | `tests/test_v13_integrity.py` |
| FR-046 | `engine/agents/technical.py` | `tests/test_v13_integrity.py` |
| FR-047 | `engine/agents/auditor.py` | `tests/test_v13_integrity.py` |
| FR-048 | `engine/reporting/report.py`, `engine/reporting/full.py` | `tests/test_v13_integrity.py` |
| FR-049 | `engine/providers/fred.py` | `tests/test_providers.py` |
| FR-050 | `engine/providers/profile.py`, `engine/instruments.py`, `engine/onboarding/etf.py` | `tests/test_profile.py`, `tests/test_onboarding.py` |
| FR-051 | `engine/providers/fred.py`, `engine/validation.py` | `tests/test_v14_audit7.py`, `tests/test_providers.py` |
| FR-052 | `engine/onboarding/etf.py`, `engine/validation.py`, `engine/scoring/decision.py` | `tests/test_v14_audit7.py` |
| FR-053 | `engine/agents/technical.py`, `engine/scoring/decision.py` | `tests/test_v14_audit7.py` |
| FR-054 | `engine/scoring/decision.py`, `engine/aqa/aqa.py` | `tests/test_v14_audit7.py` |
| FR-055 | `engine/agents/liquidity.py` | `tests/test_v14_audit7.py` |
| FR-056 | `engine/agents/auditor.py` | `tests/test_v14_audit7.py` |
| FR-057 | `engine/aqa/aqa.py` | `tests/test_v14_audit7.py`, `tests/test_aqa.py` |
| FR-019 | `AGENTS.md`, agent prompts | report footers/disclaimers |
| NFR-001 | stdlib runtime; optional `akshare`/`dev` extras | `pyproject.toml` |
| NFR-002 | deterministic engine + fixtures | `tests/`, `data/samples/generate_sample.py` |
| NFR-003 | docs + tests requirement | `AGENTS.md`, this file |
| NFR-004 | `.gitignore`, env-var config | `.env.example`, `.gitignore` |

## Key artifacts

- Production snapshot: `data/inputs/159659_production_20261218.json` (FRED + Eastmoney).
- Full reports: `reports/159659_full.html`, `reports/159659_noport_full.html`,
  `reports/159659_status_full.html`.
- Database: `data/ftea.db` (runs/reports keyed by `run_date`).
- Ledger: `data/ledger/` (JSONL recommendations/outcomes).
- Analysis notes: `reports/159659_production_call.md`, `reports/159659_real_analysis.md`.

## Change rule

When behaviour changes:

1. Update the relevant FR/NFR in `docs/requirements.md` (add IDs, do not renumber).
2. Update implementation and tests.
3. Update this traceability table and any affected agent prompt under `.opencode/agent/`.
4. Run `python -m unittest discover -s tests`, `python -m engine evaluate` and
   `python scripts/validate_schemas.py` before committing.