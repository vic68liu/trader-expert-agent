"""Deterministic Agent Quality Assurance (AQA).

Validates the produced run rather than producing market views: gate
consistency, score arithmetic, risk arithmetic, report consistency and
evidence/status integrity.
"""

from __future__ import annotations

from typing import Any, Mapping

ACTIONABLE = {"BUY", "STRONG_BUY", "SELL", "STRONG_SELL"}


def _check(checks: list[dict[str, Any]], name: str, ok: bool, detail: str) -> None:
    checks.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})


def _close(a: float, b: float, tolerance: float = 1e-4) -> bool:
    return abs(a - b) <= tolerance * max(1.0, abs(a), abs(b))


def run_aqa(result: Mapping[str, Any]) -> dict[str, Any]:
    decision = result.get("decision") or {}
    reports = result.get("reports") or {}
    checks: list[dict[str, Any]] = []
    critical: list[str] = []

    value = decision.get("decision")
    data_gate = decision.get("data_gate")
    risk_gate = decision.get("risk_gate")
    audit_gate = decision.get("audit_gate")
    excluded = decision.get("excluded_dimensions") or []
    opportunities = decision.get("opportunities") or []

    _check(checks, "data_gate_consistency", not (data_gate == "FAIL" and value != "INSUFFICIENT_DATA"),
           f"data_gate={data_gate}, decision={value}")
    _check(checks, "risk_gate_consistency",
           not (risk_gate in ("BLOCKED", "INSUFFICIENT_DATA") and value in ACTIONABLE),
           f"risk_gate={risk_gate}, decision={value}")
    _check(checks, "audit_gate_consistency",
           not (audit_gate == "FAIL" and value in ACTIONABLE), f"audit_gate={audit_gate}, decision={value}")
    _check(checks, "equity_evidence_consistency",
           not ("equity" in excluded and value in ("BUY", "STRONG_BUY")),
           f"excluded={excluded}, decision={value}")
    _check(checks, "opportunity_consistency",
           not (not opportunities and value in ("BUY", "STRONG_BUY")),
           f"opportunities={len(opportunities)}, decision={value}")

    dimension_scores = decision.get("dimension_scores") or {}
    effective = decision.get("effective_weights") or {}
    recomputed = sum(float(effective.get(name, 0.0)) * float(score) for name, score in dimension_scores.items() if score is not None)
    reported = decision.get("coverage_adjusted_score", decision.get("score"))
    _check(checks, "score_arithmetic",
           isinstance(reported, (int, float)) and _close(float(reported), recomputed),
           f"reported={reported}, recomputed={round(recomputed, 6)}")

    risk = reports.get("risk") or {}
    sizing = risk.get("position_sizing") or {}
    quantity = sizing.get("recommended_quantity")
    entry = sizing.get("entry")
    stop = sizing.get("stop_loss")
    notional = sizing.get("notional")
    risk_amount = sizing.get("risk_amount")
    utilization = sizing.get("risk_budget_utilization")
    capital = (risk.get("portfolio_exposure") or {}).get("capital")
    max_risk = sizing.get("maximum_risk_per_trade")
    trade_risk = sizing.get("risk_per_trade")
    risk_budget = sizing.get("risk_budget")
    risk_ok = True
    risk_detail = "sizing not present"
    if all(isinstance(x, (int, float)) for x in (quantity, entry, stop, notional, risk_amount)) and capital and max_risk:
        recomputed_notional = quantity * entry
        recomputed_risk = quantity * abs(entry - stop)
        expected_budget = capital * max_risk
        recomputed_util = recomputed_risk / expected_budget if expected_budget else None
        risk_ok = (
            _close(float(notional), recomputed_notional)
            and _close(float(risk_amount), recomputed_risk)
            and isinstance(risk_budget, (int, float))
            and _close(float(risk_budget), expected_budget)
            and (utilization is None or recomputed_util is None or _close(float(utilization), recomputed_util))
            and (trade_risk is None or trade_risk <= max_risk + 1e-9)
        )
        risk_detail = (
            f"notional {notional} vs {round(recomputed_notional, 2)}; "
            f"risk {risk_amount} vs {round(recomputed_risk, 2)}; "
            f"budget {risk_budget} vs {round(expected_budget, 2)}; "
            f"util {utilization} vs {None if recomputed_util is None else round(recomputed_util, 4)}"
        )
    _check(checks, "risk_arithmetic", risk_ok, risk_detail)
    _check(checks, "risk_budget_basis", risk_budget is None or (capital and max_risk and _close(float(risk_budget), capital * max_risk)),
           f"risk_budget={risk_budget}, capital*max={None if not capital or not max_risk else capital * max_risk}")

    equity = reports.get("equity") or {}
    if equity.get("status") == "insufficient_data":
        _check(checks, "equity_score_null", equity.get("fundamental_score") is None,
               f"fundamental_score={equity.get('fundamental_score')}")
    auditor = reports.get("auditor") or {}
    if auditor.get("performance_audit") == "FAIL":
        _check(checks, "audit_failure_propagation", auditor.get("audit_result") == "FAIL",
               f"performance=FAIL, overall={auditor.get('audit_result')}")
    _check(checks, "no_actionable_flag",
           bool(decision.get("no_actionable_trade")) == (not opportunities),
           f"no_actionable={decision.get('no_actionable_trade')}, opportunities={len(opportunities)}")

    markdown = result.get("markdown") or ""
    if markdown:
        _check(checks, "report_decision_consistency", isinstance(value, str) and value in markdown,
               f"decision={value} in report")
        if decision.get("no_actionable_trade"):
            _check(checks, "report_no_action", "NO ACTIONABLE TRADE" in markdown, "explicit no-action statement")
    else:
        _check(checks, "report_decision_consistency", True, "markdown not included in this result")

    for report_name in ("macro", "bond", "technical"):
        if report_name not in reports:
            continue
        report = reports.get(report_name) or {}
        has_evidence = bool(report.get("evidence") or report.get("observations"))
        _check(checks, f"evidence_{report_name}", has_evidence, "evidence/observations present")

    bond = reports.get("bond") or {}
    curve = bond.get("yield_curve") if isinstance(bond.get("yield_curve"), Mapping) else {}
    if curve.get("current_10y_2y_spread_pct") is not None and curve.get("prior_10y_2y_spread_pct") is not None:
        expected_change = (float(curve["current_10y_2y_spread_pct"]) - float(curve["prior_10y_2y_spread_pct"])) * 100
        reported_change = curve.get("spread_change_bps")
        _check(checks, "bond_spread_change",
               isinstance(reported_change, (int, float)) and _close(float(reported_change), expected_change, 0.02),
               f"reported={reported_change} bps, expected={round(expected_change, 2)} bps")
        if curve.get("movement_classification") == "VERIFIED":
            _check(checks, "bond_movement_verified", isinstance(curve.get("movement"), str),
                   f"movement={curve.get('movement')}")

    liquidity = reports.get("liquidity") or {}
    usd = liquidity.get("usd_index") if isinstance(liquidity.get("usd_index"), Mapping) else {}
    if usd:
        _check(checks, "usd_series_identity", usd.get("is_ice_dxy") is False and usd.get("series") == "DTWEXBGS",
               f"series={usd.get('series')}, is_ice_dxy={usd.get('is_ice_dxy')}")

    risk_report = reports.get("risk") or {}
    if risk_report.get("concentration_risk") is not None and (
        (risk_report.get("position_sizing") or {}).get("illustrative")
        or (risk_report.get("portfolio_exposure") or {}).get("total_value") in (0, None)
    ):
        _check(checks, "concentration_unknown", risk_report.get("concentration_risk") == "unknown",
               f"concentration={risk_report.get('concentration_risk')}")

    if decision.get("critical_issues"):
        _check(checks, "critical_consistency",
               decision.get("critical_validation_status") == "FAIL" and decision.get("decision_eligibility") != "FULL",
               f"critical={decision.get('critical_issues')}, status={decision.get('critical_validation_status')}, eligibility={decision.get('decision_eligibility')}")

    report_obj = result.get("report") if isinstance(result.get("report"), Mapping) else {}
    report_aqa = report_obj.get("aqa") if isinstance(report_obj.get("aqa"), Mapping) else {}
    if report_aqa:
        _check(checks, "aqa_report_sync", report_aqa.get("status") == (result.get("aqa") or {}).get("status"),
               f"report={report_aqa.get('status')}, aqa={(result.get('aqa') or {}).get('status')}")

    failures = [item for item in checks if item["status"] == "FAIL"]
    critical = [item["check"] for item in failures]
    return {
        "status": "FAIL" if failures else "PASS",
        "checks": checks,
        "critical_issues": critical,
    }