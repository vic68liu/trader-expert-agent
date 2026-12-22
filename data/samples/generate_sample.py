"""Generate a deterministic, realistic sample dataset for the FTEA engine.

Run: python data/samples/generate_sample.py
"""

from __future__ import annotations

import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.backtesting.strategies import verify_signal  # noqa: E402
SNAPSHOT_TIME = datetime(2026, 12, 18, 21, 0, tzinfo=timezone.utc)

TICKERS = {
    "SPY": {"base": 480.0, "drift": 0.0009, "vol": 0.008, "volume": 80_000_000, "sector": "broad_market", "asset_type": "etf", "exchange": "NYSEARCA", "name": "SPDR S&P 500 ETF Trust", "underlying": "S&P 500 Index"},
    "QQQ": {"base": 410.0, "drift": 0.0011, "vol": 0.011, "volume": 50_000_000, "sector": "technology", "asset_type": "etf", "exchange": "NASDAQ", "name": "Invesco QQQ Trust", "underlying": "NASDAQ-100 Index"},
    "TLT": {"base": 98.0, "drift": -0.0003, "vol": 0.006, "volume": 35_000_000, "sector": "government_bonds", "asset_type": "etf", "exchange": "NASDAQ", "name": "iShares 20+ Year Treasury Bond ETF", "underlying": "ICE U.S. Treasury 20+ Year Bond Index"},
    "GLD": {"base": 205.0, "drift": 0.0006, "vol": 0.007, "volume": 9_000_000, "sector": "commodities", "asset_type": "etf", "exchange": "NYSEARCA", "name": "SPDR Gold Shares", "underlying": "LBMA Gold Price"},
    "UUP": {"base": 29.0, "drift": -0.0001, "vol": 0.004, "volume": 4_000_000, "sector": "currency", "asset_type": "etf", "exchange": "NYSEARCA", "name": "Invesco DB US Dollar Index Bullish Fund", "underlying": "Deutsche Bank Long USD Currency Portfolio Index"},
}


def business_days(count: int, end: datetime) -> list[datetime]:
    days: list[datetime] = []
    cursor = end
    while len(days) < count:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor -= timedelta(days=1)
    return list(reversed(days))


def price_history(rng: random.Random, spec: dict, dates: list[datetime]) -> list[dict]:
    bars = []
    close = spec["base"]
    for date in dates:
        change = spec["drift"] + rng.gauss(0, spec["vol"])
        previous = close
        close = max(1.0, close * (1.0 + change))
        high = max(previous, close) * (1.0 + abs(rng.gauss(0, spec["vol"] / 2)))
        low = min(previous, close) * (1.0 - abs(rng.gauss(0, spec["vol"] / 2)))
        volume = int(spec["volume"] * (0.7 + rng.random() * 0.6))
        bars.append(
            {
                "date": date.date().isoformat(),
                "open": round(previous, 2),
                "high": round(high, 2),
                "low": round(low, 2),
                "close": round(close, 2),
                "volume": volume,
            }
        )
    return bars


def metric(value, observation: datetime, source: str, unit: str, frequency: str, derivation: dict | None = None) -> dict:
    result = {
        "value": value,
        "observation_date": observation.isoformat().replace("+00:00", "Z"),
        "release_date": observation.isoformat().replace("+00:00", "Z"),
        "source": source,
        "unit": unit,
        "frequency": frequency,
    }
    if derivation is not None:
        result["derivation"] = derivation
    return result


def walk(rng: random.Random, start: float, drift: float, vol: float, count: int = 40) -> list[float]:
    values = []
    current = start
    for _ in range(count):
        current *= 1.0 + drift + rng.gauss(0, vol)
        values.append(round(current, 4))
    return values


def main() -> None:
    rng = random.Random(0)
    dates = business_days(400, SNAPSHOT_TIME - timedelta(days=1))
    histories = {ticker: price_history(rng, spec, dates) for ticker, spec in TICKERS.items()}
    latest = {ticker: bars[-1]["close"] for ticker, bars in histories.items()}

    signal_specs = [
        {"ticker": "SPY", "strategy": "ma_crossover", "params": {"fast": 3, "slow": 10}},
        {"ticker": "QQQ", "strategy": "rsi_reversion", "params": {"period": 14, "buy_below": 30, "sell_above": 70}},
    ]
    signal_items = []
    for spec in signal_specs:
        prices = [bar["close"] for bar in histories[spec["ticker"]]]
        verification = verify_signal(spec["strategy"], prices, spec["params"])
        signal_items.append(
            {
                "ticker": spec["ticker"],
                "signal": verification["derived_signal"],
                "strategy": spec["strategy"],
                "params": spec["params"],
                "generated_at": SNAPSHOT_TIME.isoformat().replace("+00:00", "Z"),
                "reference_price": metric(latest[spec["ticker"]], SNAPSHOT_TIME, "Market data", "USD", "daily"),
            }
        )

    macro_date = datetime(2026, 12, 5, tzinfo=timezone.utc)
    fed_date = datetime(2026, 12, 16, tzinfo=timezone.utc)
    gdp_date = datetime(2026, 10, 29, tzinfo=timezone.utc)
    market_date = SNAPSHOT_TIME

    snapshot = {
        "dataset_id": "market_snapshot_20261218",
        "timestamp": SNAPSHOT_TIME.isoformat().replace("+00:00", "Z"),
        "market": "GLOBAL",
        "data": {
            "macro": {
                "us_cpi_yoy": metric(
                    2.9, macro_date, "FRED", "percent", "monthly",
                    {"source_series": "CPIAUCSL", "current_value": 102.9, "previous_value": 100.0,
                     "formula": "(current / previous - 1) * 100", "periods": 13,
                     "calculation_status": "VERIFIED"},
                ),
                "us_gdp_growth": metric(
                    2.8, gdp_date, "BEA/FRED", "percent_yoy", "quarterly",
                    {"source_series": "GDPC1", "current_value": 102.8, "previous_value": 100.0,
                     "formula": "(current / previous - 1) * 100", "periods": 5,
                     "calculation_status": "VERIFIED"},
                ),
                "us_unemployment": metric(4.2, macro_date, "BLS/FRED", "percent", "monthly"),
                "fed_funds_rate": metric(4.25, fed_date, "Federal Reserve", "percent", "event"),
            },
            "bonds": {
                "us_2y_yield": metric(4.10, market_date, "US Treasury", "percent", "daily"),
                "us_5y_yield": metric(4.20, market_date, "US Treasury", "percent", "daily"),
                "us_10y_yield": metric(4.35, market_date, "US Treasury", "percent", "daily"),
                "us_30y_yield": metric(4.60, market_date, "US Treasury", "percent", "daily"),
                "us_10y_2y_spread": metric(0.25, market_date, "Calculated", "percent", "daily"),
                "credit_spread": metric(3.20, market_date, "ICE BofA", "percent", "daily"),
                "history": {"us_10y_yield": [round(4.55 - i * 0.005, 3) for i in range(40)]},
            },
            "liquidity": {
                "usd_broad_index": metric(103.8, market_date, "Market data", "index", "daily"),
                "fed_balance_sheet": metric(7.1e12, market_date, "Federal Reserve", "USD", "weekly"),
                "reverse_repo": metric(3.2e11, market_date, "NY Fed", "USD", "daily"),
                "treasury_general_account": metric(7.8e11, market_date, "US Treasury", "USD", "daily"),
                "m2": metric(21.6e12, market_date, "FRED", "USD", "monthly"),
                "history": {
                    "fed_balance_sheet": walk(rng, 6.9e12, 0.0012, 0.0004),
                    "usd_broad_index": walk(rng, 106.0, -0.0009, 0.0015),
                    "reverse_repo": walk(rng, 4.2e11, -0.006, 0.004),
                    "treasury_general_account": walk(rng, 8.6e11, -0.002, 0.006),
                    "m2": walk(rng, 21.3e12, 0.0012, 0.0003),
                },
            },
            "equities": [
                {
                    "ticker": ticker,
                    "asset_type": spec["asset_type"],
                    "exchange": spec["exchange"],
                    "currency": "USD",
                    "official_name": spec["name"],
                    "underlying_index": spec["underlying"],
                    "identity_status": "VERIFIED",
                    "identity_source": "sample instrument master",
                    "sector": spec["sector"],
                    "price": metric(latest[ticker], market_date, "Market data", "USD", "daily"),
                    "volume": metric(histories[ticker][-1]["volume"], market_date, "Market data", "shares", "daily"),
                }
                for ticker, spec in TICKERS.items()
            ],
            "fundamentals": {
                "SPY": {
                    "pe": 24.5,
                    "forward_pe": 21.8,
                    "revenue_growth": 6.5,
                    "earnings_growth": 9.2,
                    "roe": 18.4,
                    "debt_equity": 0.6,
                    "free_cash_flow_margin": 0.14,
                    "underlying_index": "S&P 500 Index",
                    "aum": 500_000_000_000,
                    "expense_ratio": 0.000945,
                    "tracking_error": 0.0003,
                },
                "QQQ": {
                    "pe": 31.2,
                    "forward_pe": 26.4,
                    "revenue_growth": 11.0,
                    "earnings_growth": 15.5,
                    "roe": 22.1,
                    "debt_equity": 0.45,
                    "free_cash_flow_margin": 0.21,
                    "underlying_index": "NASDAQ-100 Index",
                    "aum": 250_000_000_000,
                    "expense_ratio": 0.002,
                    "tracking_error": 0.0005,
                },
            },
            "commodities": {
                "gold": metric(205.4, market_date, "Market data", "USD", "daily"),
                "oil": metric(71.3, market_date, "Market data", "USD", "daily"),
            },
            "price_history": histories,
            "signals": signal_items,
        },
        "metadata": {
            "provider": "synthetic_sample",
            "currency": "USD",
            "data_quality": "verified",
            "missing_fields": [],
        },
    }

    capital = 1_000_000.0
    positions = [
        {"ticker": "SPY", "quantity": 100, "price": latest["SPY"], "sector": "broad_market", "asset_class": "equity"},
        {"ticker": "QQQ", "quantity": 40, "price": latest["QQQ"], "sector": "technology", "asset_class": "equity"},
        {"ticker": "TLT", "quantity": 150, "price": latest["TLT"], "sector": "government_bonds", "asset_class": "bond"},
        {"ticker": "GLD", "quantity": 50, "price": latest["GLD"], "sector": "commodities", "asset_class": "commodity"},
    ]
    equity_history = walk(rng, capital, 0.0008, 0.004, 90)
    portfolio = {
        "capital": capital,
        "positions": positions,
        "equity_history": equity_history,
        "risk_limits": {
            "max_position_pct": 0.10,
            "max_sector_pct": 0.30,
            "max_drawdown_pct": 0.20,
            "max_portfolio_leverage": 1.5,
            "risk_per_trade": 0.004,
            "max_correlation": 0.85,
        },
    }
    proposed_trade = {
        "ticker": "GLD",
        "direction": "BUY",
        "entry": latest["GLD"],
        "stop_loss": round(latest["GLD"] * 0.95, 2),
        "risk_per_trade": 0.004,
    }

    (HERE / "market_snapshot_sample.json").write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    (HERE / "portfolio_sample.json").write_text(json.dumps(portfolio, indent=2), encoding="utf-8")
    (HERE / "proposed_trade_sample.json").write_text(json.dumps(proposed_trade, indent=2), encoding="utf-8")
    print("wrote sample snapshot, portfolio and proposed trade to", HERE)


if __name__ == "__main__":
    main()