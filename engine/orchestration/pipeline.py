"""Orchestration pipeline mirroring workflows/daily-market-analysis.md."""

from __future__ import annotations

from typing import Any, Mapping

from ..agents import auditor, bond, equity, liquidity, macro, risk, technical
from ..aqa import run_aqa
from ..config import EngineConfig, load_config
from ..reporting.report import build_report, render_markdown
from ..scoring.decision import run_decision
from ..validation import validate_snapshot


def _safe(analyzer, *args, **kwargs) -> dict[str, Any]:
    try:
        return analyzer(*args, **kwargs)
    except Exception as exc:  # defensive: one agent must not crash the committee
        return {
            "agent": getattr(analyzer, "__module__", "unknown").split(".")[-1] + "_agent",
            "status": "failed",
            "error": str(exc),
            "confidence": 0.0,
            "findings": [],
            "risks": [f"agent failed: {exc}"],
        }


def run_analysis(
    snapshot: Mapping[str, Any],
    portfolio: Mapping[str, Any] | None = None,
    proposed_trade: Mapping[str, Any] | None = None,
    config: EngineConfig | None = None,
) -> dict[str, Any]:
    config = config or EngineConfig()
    validation = validate_snapshot(snapshot, config)

    reports = {
        "macro": _safe(macro.analyze, snapshot),
        "liquidity": _safe(liquidity.analyze, snapshot),
        "bond": _safe(bond.analyze, snapshot),
        "equity": _safe(equity.analyze, snapshot),
        "technical": _safe(technical.analyze, snapshot),
        "risk": _safe(risk.analyze, snapshot, portfolio, proposed_trade, config),
        "auditor": _safe(auditor.analyze, snapshot),
    }

    decision = run_decision(reports, validation, config, proposed_trade)
    result = {
        "validation": validation.to_dict(),
        "reports": reports,
        "decision": decision,
    }
    report = build_report(result, snapshot=snapshot)
    result["report"] = report
    result["markdown"] = render_markdown(report, result)
    result["aqa"] = run_aqa(result)
    result["report"] = build_report(result, snapshot=snapshot)
    result["markdown"] = render_markdown(result["report"], result)
    result["aqa"] = run_aqa(result)
    result["report"] = build_report(result, snapshot=snapshot)
    result["markdown"] = render_markdown(result["report"], result)
    return result


def run_from_files(
    snapshot_path: str,
    portfolio_path: str | None = None,
    trade_path: str | None = None,
    config_dir: str | None = None,
) -> dict[str, Any]:
    import json
    from pathlib import Path

    with Path(snapshot_path).open("r", encoding="utf-8") as handle:
        snapshot = json.load(handle)
    portfolio = None
    if portfolio_path:
        with Path(portfolio_path).open("r", encoding="utf-8") as handle:
            portfolio = json.load(handle)
    trade = None
    if trade_path:
        with Path(trade_path).open("r", encoding="utf-8") as handle:
            trade = json.load(handle)
    config = load_config(config_dir) if config_dir else EngineConfig()
    return run_analysis(snapshot, portfolio, trade, config)