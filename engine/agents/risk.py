"""Risk agent: independent portfolio risk authority with veto power."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from ..config import EngineConfig
from ..contracts import add_evidence, new_report
from ..portfolio.risk import (
    correlation,
    expected_shortfall,
    max_drawdown,
    normalize_asset_class,
    position_size,
    returns_from_prices,
    stress_test,
    value_at_risk,
    weighted_returns,
)
from ._helpers import closes

APPROVED = "APPROVED"
RESTRICTED = "APPROVED_WITH_RESTRICTIONS"
REJECTED = "REJECTED"
INSUFFICIENT = "INSUFFICIENT_DATA"


def _position_value(position: Mapping[str, Any], snapshot: Mapping[str, Any]) -> float | None:
    quantity = position.get("quantity")
    price = position.get("price")
    if not isinstance(price, (int, float)) or isinstance(price, bool):
        ticker = position.get("ticker")
        if isinstance(ticker, str):
            history = closes(snapshot, ticker)
            price = history[-1] if history else None
    if not isinstance(quantity, (int, float)) or isinstance(quantity, bool):
        return None
    if not isinstance(price, (int, float)) or isinstance(price, bool):
        return None
    return float(quantity) * float(price)


def analyze(
    snapshot: Mapping[str, Any],
    portfolio: Mapping[str, Any] | None = None,
    proposed_trade: Mapping[str, Any] | None = None,
    config: EngineConfig | None = None,
) -> dict[str, Any]:
    config = config or EngineConfig()
    report = new_report("risk_agent", snapshot)
    limits = dict(config.risk_limits)
    if isinstance(portfolio, Mapping) and isinstance(portfolio.get("risk_limits"), Mapping):
        limits.update(portfolio["risk_limits"])

    if not isinstance(portfolio, Mapping):
        report.status = "insufficient_data"
        report.confidence = 0.0
        report.limitations.append("no portfolio supplied; cannot size or approve a trade")
        report.extra.update(
            {
                "portfolio_risk": "unknown",
                "max_drawdown": None,
                "portfolio_exposure": {},
                "concentration_risk": "unknown",
                "stress_test": [],
                "position_sizing": {
                    "maximum_risk_per_trade": limits.get("risk_per_trade"),
                    "recommended_quantity": None,
                },
                "risk_decision": INSUFFICIENT,
                "restrictions": ["portfolio capital and positions are required"],
                "risk_score": 0.0,
            }
        )
        return report.to_dict()

    capital = portfolio.get("capital")
    positions = portfolio.get("positions")
    if not isinstance(capital, (int, float)) or isinstance(capital, bool) or capital <= 0 or not isinstance(positions, list):
        report.status = "insufficient_data"
        report.confidence = 0.0
        report.limitations.append("portfolio is missing capital or positions")
        report.extra.update(
            {
                "portfolio_risk": "unknown",
                "max_drawdown": None,
                "portfolio_exposure": {},
                "concentration_risk": "unknown",
                "stress_test": [],
                "position_sizing": {"maximum_risk_per_trade": limits.get("risk_per_trade"), "recommended_quantity": None},
                "risk_decision": INSUFFICIENT,
                "restrictions": ["valid portfolio capital and positions are required"],
                "risk_score": 0.0,
            }
        )
        return report.to_dict()

    capital = float(capital)
    positions = [item for item in positions if isinstance(item, Mapping)]
    values: dict[str, float] = {}
    sectors: dict[str, float] = {}
    asset_classes: dict[str, float] = {}
    missing_prices: list[str] = []
    for position in positions:
        ticker = str(position.get("ticker") or "")
        value = _position_value(position, snapshot)
        if value is None:
            missing_prices.append(ticker or "<unknown>")
            continue
        values[ticker] = values.get(ticker, 0.0) + value
        sector = str(position.get("sector") or "unknown")
        sectors[sector] = sectors.get(sector, 0.0) + value
        asset_class = normalize_asset_class(str(position.get("asset_class") or position.get("asset_type") or "equity"))
        asset_classes[asset_class] = asset_classes.get(asset_class, 0.0) + value

    total_value = sum(values.values())
    weights = {ticker: value / capital for ticker, value in values.items()}
    sector_weights = {sector: value / capital for sector, value in sectors.items()}
    class_weights = {asset_class: value / capital for asset_class, value in asset_classes.items()}
    leverage = total_value / capital

    warnings: list[str] = []
    restrictions: list[str] = []
    hard_breaches: list[str] = []

    max_position = float(limits.get("max_position_pct", 0.10))
    for ticker, weight in sorted(weights.items(), key=lambda item: item[1], reverse=True):
        if weight > max_position:
            hard_breaches.append(f"{ticker} weight {weight:.1%} exceeds {max_position:.0%}")
    max_sector = float(limits.get("max_sector_pct", 0.30))
    for sector, weight in sector_weights.items():
        if sector != "unknown" and weight > max_sector:
            hard_breaches.append(f"sector {sector} weight {weight:.1%} exceeds {max_sector:.0%}")
    if leverage > float(limits.get("max_portfolio_leverage", 1.0)) + 1e-9:
        hard_breaches.append(f"leverage {leverage:.2f}x exceeds configured maximum")

    drawdown_info = {"max_drawdown": None, "peak": None, "trough": None}
    equity_history = portfolio.get("equity_history")
    if isinstance(equity_history, list) and equity_history:
        drawdown_info = max_drawdown([float(value) for value in equity_history if isinstance(value, (int, float))])
    drawdown = drawdown_info["max_drawdown"]
    if drawdown is not None and abs(drawdown) > float(limits.get("max_drawdown_pct", 0.20)):
        hard_breaches.append(f"drawdown {abs(drawdown):.1%} exceeds {limits.get('max_drawdown_pct', 0.20):.0%}")

    returns_by_asset: dict[str, Sequence[float]] = {}
    for ticker in weights:
        prices = closes(snapshot, ticker)
        if len(prices) > 2:
            returns_by_asset[ticker] = returns_from_prices(prices)
    portfolio_returns = weighted_returns(weights, returns_by_asset) if returns_by_asset else []
    var = value_at_risk(portfolio_returns, 0.95, capital)
    es = expected_shortfall(portfolio_returns, 0.95, capital)

    correlations: list[dict[str, Any]] = []
    tickers = list(weights)
    max_correlation = float(limits.get("max_correlation", 0.85))
    for i, first in enumerate(tickers):
        for second in tickers[i + 1 :]:
            if first in returns_by_asset and second in returns_by_asset:
                value = correlation(returns_by_asset[first], returns_by_asset[second])
                if value is not None:
                    correlations.append({"pair": [first, second], "correlation": value})
                    if value > max_correlation:
                        restrictions.append(
                            f"{first}/{second} correlation {value:.2f} exceeds {max_correlation:.2f}"
                        )

    assumed = bool(portfolio.get("assumed"))
    positions_present = isinstance(portfolio.get("positions"), list)
    if assumed or not positions_present:
        concentration = "unknown"
        portfolio_data_status = "MISSING"
    elif not weights or total_value == 0:
        concentration = "unknown"
        portfolio_data_status = "EMPTY"
    elif drawdown is None or not returns_by_asset:
        concentration = "high" if any(weight > max_position * 0.8 for weight in weights.values()) else "partial"
        portfolio_data_status = "PARTIAL"
    else:
        concentration = "high" if any(weight > max_position * 0.8 for weight in weights.values()) else "low"
        portfolio_data_status = "COMPLETE"

    sizing: dict[str, Any] = {
        "maximum_risk_per_trade": float(limits.get("risk_per_trade", 0.01)),
        "recommended_quantity": None,
        "notional": None,
        "portfolio_pct": None,
        "risk_budget_utilization": None,
        "binding_constraint": None,
    }
    if isinstance(proposed_trade, Mapping):
        entry = proposed_trade.get("entry")
        stop = proposed_trade.get("stop_loss")
        max_risk_pct = float(limits.get("risk_per_trade", 0.01))
        risk_pct = float(proposed_trade.get("risk_per_trade", max_risk_pct))
        if risk_pct > max_risk_pct:
            hard_breaches.append(
                f"trade risk {risk_pct:.2%} exceeds maximum {max_risk_pct:.2%}"
            )
            risk_pct = max_risk_pct
        proposed_ticker = str(proposed_trade.get("ticker") or "")
        if isinstance(entry, (int, float)) and isinstance(stop, (int, float)):
            sized = position_size(capital, risk_pct, float(entry), float(stop))
            stop_distance = abs(float(entry) - float(stop))
            existing_value = values.get(proposed_ticker, 0.0)
            cap_value = max(0.0, max_position * capital - existing_value)
            cap_quantity = cap_value / float(entry) if float(entry) > 0 else 0.0
            risk_quantity = float(sized["quantity"] or 0.0)
            if cap_quantity <= 0:
                hard_breaches.append(f"no room for {proposed_ticker} under the {max_position:.0%} position cap")
                recommended_quantity = 0.0
                binding = "position_cap"
            else:
                recommended_quantity = min(risk_quantity, cap_quantity)
                binding = "risk_budget" if risk_quantity <= cap_quantity else "position_cap"
            actual_risk = recommended_quantity * stop_distance
            risk_budget = capital * max_risk_pct
            sizing.update(
                {
                    "recommended_quantity": round(recommended_quantity, 4),
                    "risk_based_quantity": round(risk_quantity, 4),
                    "cap_based_quantity": round(cap_quantity, 4),
                    "notional": round(recommended_quantity * float(entry), 2),
                    "portfolio_pct": round(recommended_quantity * float(entry) / capital, 6),
                    "risk_amount": round(actual_risk, 2),
                    "actual_risk_pct": round(actual_risk / capital, 6),
                    "risk_per_trade": risk_pct,
                    "maximum_risk_per_trade": max_risk_pct,
                    "risk_budget": round(risk_budget, 2),
                    "risk_budget_basis": "capital * maximum_risk_per_trade",
                    "risk_budget_utilization": None if risk_budget == 0 else round(actual_risk / risk_budget, 4),
                    "binding_constraint": binding,
                    "entry": float(entry),
                    "stop_loss": float(stop),
                    "stop_distance": round(stop_distance, 6),
                    "illustrative": assumed,
                }
            )
            if binding == "position_cap" and recommended_quantity > 0:
                restrictions.append(
                    f"{proposed_ticker} capped at {sizing['portfolio_pct']:.1%} of capital "
                    f"(max {max_position:.0%}); risk budget only {sizing['risk_budget_utilization']:.0%} used"
                )
        else:
            restrictions.append("proposed trade lacks entry or stop-loss; sizing not computed")
    elif proposed_trade is not None:
        warnings.append("proposed trade is malformed")

    if missing_prices:
        warnings.append(f"missing prices for: {', '.join(missing_prices)}")

    stress = stress_test(class_weights) if class_weights else []
    worst_stress = min((item["impact_pct"] for item in stress), default=None)

    if assumed:
        decision = INSUFFICIENT
        risk_score = 0.0
        restrictions.append("portfolio capital is assumed, not confirmed by the user")
    elif hard_breaches:
        decision = REJECTED
        risk_score = -1.0
    elif drawdown is None and not portfolio_returns:
        decision = RESTRICTED
        risk_score = 0.1
        restrictions.append("portfolio drawdown/VaR unavailable; approval is restricted")
    elif restrictions:
        decision = RESTRICTED
        risk_score = 0.1
    else:
        decision = APPROVED
        risk_score = 0.5

    if assumed:
        report.limitations.append("portfolio capital is an assumed default, not user-confirmed")
    if drawdown is None:
        report.limitations.append("no equity history supplied; drawdown not computed")
    if not portfolio_returns:
        report.limitations.append("no price history supplied; VaR/ES not computed")
    report.confidence = round(0.55 + 0.2 * (1 if portfolio_returns else 0) + 0.2 * (1 if drawdown is not None else 0) - (0.1 if assumed else 0), 2)
    report.data_quality = "verified" if not report.limitations else "partial"

    if hard_breaches:
        portfolio_risk = "high"
        trade_risk = "elevated"
    elif drawdown is None and not portfolio_returns:
        portfolio_risk = "unknown"
        trade_risk = "elevated" if restrictions else "moderate"
    else:
        portfolio_risk = "elevated" if restrictions else "moderate"
        trade_risk = "moderate" if restrictions else "low"
    if not stress:
        market_risk = "unknown"
    elif worst_stress is not None and worst_stress <= -0.15:
        market_risk = "high"
    elif worst_stress is not None and worst_stress <= -0.08:
        market_risk = "elevated"
    else:
        market_risk = "moderate"
    report.findings.append(
        f"Portfolio risk {portfolio_risk}; trade risk {trade_risk}; market risk {market_risk}; "
        f"leverage {leverage:.2f}x; decision {decision}."
    )
    for breach in hard_breaches:
        report.risks.append(breach)
    for restriction in restrictions:
        report.risks.append(restriction)

    add_evidence(
        report,
        "Position size formula",
        calculation="position = (capital * risk_per_trade) / |entry - stop_loss|",
    )
    add_evidence(report, "Stress test worst case", calculation=f"worst impact {worst_stress}")

    report.watch_indicators.extend(["portfolio_drawdown", "position_concentration", "correlation"])

    report.extra.update(
        {
            "portfolio_risk": portfolio_risk,
            "trade_risk": trade_risk,
            "market_risk": market_risk,
            "portfolio_assumed": assumed,
            "max_drawdown": drawdown,
            "drawdown_detail": drawdown_info,
            "portfolio_exposure": {
                "by_asset_class": {key: round(value, 4) for key, value in class_weights.items()},
                "by_sector": {key: round(value, 4) for key, value in sector_weights.items()},
                "by_ticker": {key: round(value, 4) for key, value in weights.items()},
                "leverage": round(leverage, 4),
                "total_value": round(total_value, 2),
                "capital": capital,
            },
            "concentration_risk": concentration,
            "portfolio_data_status": portfolio_data_status,
            "correlation": correlations,
            "var_95": var,
            "expected_shortfall_95": es,
            "stress_test": stress,
            "position_sizing": sizing,
            "risk_decision": decision,
            "risk_dimensions": {
                "trade_risk": trade_risk,
                "portfolio_risk": portfolio_risk,
                "market_risk": market_risk,
                "liquidity_risk": "unknown" if not portfolio_returns else "estimated from available history",
            },
            "restrictions": restrictions,
            "warnings": warnings,
            "risk_score": round(risk_score, 3),
        }
    )
    return report.to_dict()