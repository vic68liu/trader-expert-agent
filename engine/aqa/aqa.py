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

    if decision.get("decision_eligibility") == "BLOCKED":
        _check(checks, "candidate_null_when_blocked",
               decision.get("candidate") is None and decision.get("candidate_status") == "NOT_AUTHORIZED",
               f"candidate={decision.get('candidate')}, status={decision.get('candidate_status')}")

    _check(checks, "critical_validation_status",
           decision.get("critical_validation_status") != "FAIL",
           f"critical_validation_status={decision.get('critical_validation_status')}, critical={decision.get('critical_issues')}")

    liquidity = reports.get("liquidity") or {}
    if liquidity:
        if liquidity.get("status") == "insufficient_data":
            _check(checks, "liquidity_eligibility",
                   liquidity.get("liquidity_score") is None
                   and liquidity.get("liquidity_regime") == "unknown"
                   and liquidity.get("liquidity_calculation_status") == "INSUFFICIENT_DATA",
                   f"score={liquidity.get('liquidity_score')}, regime={liquidity.get('liquidity_regime')}, status={liquidity.get('liquidity_calculation_status')}")
        eligible = liquidity.get("eligible_components") or []
        score = liquidity.get("liquidity_score")
        contributions = [
            item.get("contribution_to_score")
            for item in (liquidity.get("component_assessment") or {}).values()
            if isinstance(item, Mapping) and item.get("eligible")
        ]
        if score is not None and contributions:
            recomputed = max(-1.0, min(1.0, sum(value or 0.0 for value in contributions)))
            _check(checks, "liquidity_score_recompute", _close(float(score), recomputed, 0.01),
                   f"score={score}, recomputed={round(recomputed, 4)}, eligible={eligible}")

    validation = result.get("validation") if isinstance(result.get("validation"), Mapping) else {}
    derivation_checks = validation.get("derivation_checks") or []
    if derivation_checks:
        bad = [item.get("field") for item in derivation_checks if item.get("status") != "VERIFIED"]
        _check(checks, "macro_derivation", not bad, f"unverified derivations: {bad or 'none'}")

    if decision.get("timestamp_alignment_status") is not None:
        _check(checks, "data_cutoff_alignment", decision.get("timestamp_alignment_status") == "VERIFIED",
               f"timestamp_alignment_status={decision.get('timestamp_alignment_status')}")

    equity_assets = (reports.get("equity") or {}).get("assets") or []
    unverified = [item.get("ticker") for item in equity_assets if isinstance(item, Mapping) and item.get("identity_status") != "VERIFIED"]
    if equity_assets:
        _check(checks, "instrument_master_identity", not unverified, f"unverified instruments: {unverified or 'none'}")

    if reports.get("technical"):
        technical = reports.get("technical") or {}
        _check(checks, "technical_raw_price_evidence",
               bool(technical.get("price_source")) and bool(technical.get("price_observation_date")) and "adjustment" in technical,
               f"source={technical.get('price_source')}, observed={technical.get('price_observation_date')}, adjustment={technical.get('adjustment')}")

    if liquidity:
        calc_status = liquidity.get("liquidity_calculation_status")
        eligibility = liquidity.get("liquidity_eligibility")
        expected = {"OK": "ELIGIBLE", "PARTIAL_VALID": "CONDITIONAL", "INSUFFICIENT_DATA": "BLOCKED"}.get(calc_status)
        _check(checks, "liquidity_partial_coverage_gate", expected is not None and eligibility == expected,
               f"calculation={calc_status}, eligibility={eligibility}")

    auditor = reports.get("auditor") or {}
    if auditor.get("timestamp_validation") is not None:
        reasons = auditor.get("failure_reasons") or []
        consistent = (auditor.get("timestamp_validation") != "FAIL" or "LOOKAHEAD_BIAS_DETECTED" in reasons) and (
            auditor.get("signal_audit") != "PASS" or "SIGNAL_REPRODUCIBILITY_FAIL" not in reasons
        )
        _check(checks, "auditor_failure_reasons", consistent,
               f"signal={auditor.get('signal_audit')}, timestamp={auditor.get('timestamp_validation')}, reasons={reasons}")

    investment_eligibility_value = decision.get("investment_eligibility")
    if investment_eligibility_value is not None:
        blockers = decision.get("investment_blockers") or []
        consistent = (investment_eligibility_value == "ELIGIBLE_FOR_HUMAN_REVIEW" and not blockers) or (
            investment_eligibility_value == "BLOCKED" and bool(blockers)
        )
        _check(checks, "investment_eligibility_consistency", consistent,
               f"eligibility={investment_eligibility_value}, blockers={blockers}")

    report_obj = result.get("report") if isinstance(result.get("report"), Mapping) else {}
    report_aqa = report_obj.get("aqa") if isinstance(report_obj.get("aqa"), Mapping) else {}
    if report_aqa:
        _check(checks, "aqa_report_sync", report_aqa.get("status") == (result.get("aqa") or {}).get("status"),
               f"report={report_aqa.get('status')}, aqa={(result.get('aqa') or {}).get('status')}")

    technical_names = {"score_arithmetic", "risk_arithmetic", "risk_budget_basis", "report_decision_consistency", "report_no_action", "aqa_report_sync"}
    eligibility_prefixes = ("candidate_", "critical_", "equity_evidence", "opportunity_consistency", "no_actionable")
    for item in checks:
        name = item["check"]
        if name in technical_names:
            item["layer"] = "technical"
        elif name == "critical_validation_status":
            item["layer"] = "business"
        elif name.startswith(eligibility_prefixes):
            item["layer"] = "eligibility"
        else:
            item["layer"] = "business"

    technical_fail = any(item["status"] == "FAIL" and item["layer"] == "technical" for item in checks)
    business_fail = any(item["status"] == "FAIL" and item["layer"] == "business" for item in checks)
    eligibility_blocked = (
        decision.get("decision_eligibility") == "BLOCKED"
        or decision.get("critical_validation_status") == "FAIL"
        or decision.get("investment_eligibility") == "BLOCKED"
        or bool(decision.get("investment_blockers"))
    )
    technical_validation = "FAIL" if technical_fail else "PASS"
    business_validation = "FAIL" if business_fail else "PASS"
    investment_eligibility = "BLOCKED" if eligibility_blocked else "ELIGIBLE"
    overall = "FAIL" if (technical_fail or business_fail or eligibility_blocked) else "PASS"

    failures = [item for item in checks if item["status"] == "FAIL"]
    critical = [item["check"] for item in failures]
    return {
        "status": overall,
        "technical_validation": technical_validation,
        "business_validation": business_validation,
        "investment_eligibility": investment_eligibility,
        "overall_status": overall,
        "checks": checks,
        "critical_issues": critical,
    }