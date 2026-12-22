"""ETF profile enrichment from Eastmoney fund pages (identity, AUM, fee, index).

Values are parsed from public pages and written to the instrument master only when
explicitly requested. Missing/unparseable fields stay ``None``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Mapping

from ..instruments import DEFAULT_MASTER, infer_exchange
from .http import fetch_text

TextFetcher = Callable[[str, Mapping[str, Any]], str]

PINGZHONG_URL = "https://fund.eastmoney.com/pingzhongdata/{ticker}.js"
F10_URL = "https://fundf10.eastmoney.com/jbgk_{ticker}.html"


def _parse_scale(js: str) -> float | None:
    match = re.search(r"Data_fluctuationScale\s*=\s*(\{.*?\});", js, re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
        series = data.get("series") or []
        latest = series[-1].get("y") if series else None
        return float(latest) if latest is not None else None
    except (json.JSONDecodeError, TypeError, ValueError, AttributeError, IndexError):
        return None


def fetch_etf_profile(ticker: str, text_fetcher: TextFetcher = fetch_text) -> dict[str, Any]:
    js = text_fetcher(PINGZHONG_URL.format(ticker=ticker), {})
    f10 = text_fetcher(F10_URL.format(ticker=ticker), {})
    name_match = re.search(r'fS_name\s*=\s*"([^"]+)"', js)
    scale_yi = _parse_scale(js)
    fee_match = re.search(r"管理费率</th><td>([0-9.]+)%", f10)
    index_match = re.search(r"跟踪标的</th><td>([^<]+)", f10)
    return {
        "ticker": ticker,
        "official_name": name_match.group(1).strip() if name_match else None,
        "exchange": infer_exchange(ticker),
        "instrument_type": "etf",
        "currency": "CNY",
        "underlying_index": index_match.group(1).strip() if index_match else None,
        "aum": scale_yi * 1e8 if scale_yi is not None else None,
        "expense_ratio": float(fee_match.group(1)) / 100.0 if fee_match else None,
        "tracking_error": None,
        "source": "Eastmoney fund page (pingzhongdata/F10)",
    }


def update_master(
    ticker: str,
    profile: Mapping[str, Any],
    master_path: str | Path | None = None,
) -> Path:
    path = Path(master_path) if master_path else DEFAULT_MASTER
    data: dict[str, Any] = {}
    if path.exists():
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    current = dict(data.get(ticker) or {})
    for key in ("official_name", "exchange", "instrument_type", "currency", "underlying_index", "aum", "expense_ratio", "tracking_error", "source"):
        value = profile.get(key)
        if value is not None:
            current[key] = value
    data[ticker] = current
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return path