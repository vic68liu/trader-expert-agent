"""Equity/FX/commodity price connectors (Yahoo Finance and Stooq)."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from .akshare import AkShareConnector
from .http import fetch_json, fetch_text
from .models import ProviderError

TextFetcher = Callable[[str, Mapping[str, Any]], str]


class YahooFinanceConnector:
    CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"

    def __init__(self, fetcher=fetch_json) -> None:
        self.fetcher = fetcher

    def price_history(self, ticker: str, range_: str = "2y", interval: str = "1d") -> list[dict[str, Any]]:
        payload = self.fetcher(
            self.CHART_URL.format(ticker=ticker),
            {"range": range_, "interval": interval, "events": "history"},
        )
        if not isinstance(payload, Mapping):
            raise ProviderError("unexpected Yahoo response")
        try:
            result = payload["chart"]["result"][0]
            timestamps = result["timestamp"]
            quote = result["indicators"]["quote"][0]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"unexpected Yahoo chart payload for {ticker}") from exc
        bars: list[dict[str, Any]] = []
        for index, stamp in enumerate(timestamps):
            close = quote.get("close", [None] * len(timestamps))[index]
            if close is None:
                continue
            bar: dict[str, Any] = {
                "date": datetime.fromtimestamp(int(stamp), tz=timezone.utc).date().isoformat(),
                "close": round(float(close), 4),
            }
            for field in ("open", "high", "low"):
                values = quote.get(field) or []
                if index < len(values) and values[index] is not None:
                    bar[field] = round(float(values[index]), 4)
            volume = (quote.get("volume") or [])
            if index < len(volume) and volume[index] is not None:
                bar["volume"] = float(volume[index])
            bars.append(bar)
        if not bars:
            raise ProviderError(f"no usable bars for {ticker}")
        return bars


class StooqConnector:
    CSV_URL = "https://stooq.com/q/d/l/"

    def __init__(self, fetcher: TextFetcher = fetch_text) -> None:
        self.fetcher = fetcher

    def price_history(self, symbol: str) -> list[dict[str, Any]]:
        text = self.fetcher(self.CSV_URL, {"s": symbol, "i": "d"})
        reader = csv.DictReader(io.StringIO(text.strip()))
        if reader.fieldnames is None or "Date" not in reader.fieldnames or "Close" not in reader.fieldnames:
            raise ProviderError(f"unexpected Stooq CSV for {symbol}")
        bars: list[dict[str, Any]] = []
        for row in reader:
            date = (row.get("Date") or "").strip()
            close = row.get("Close")
            if not date or close in (None, "", "N/A"):
                continue
            try:
                bar: dict[str, Any] = {"date": date, "close": float(close)}
                for source, target in (("Open", "open"), ("High", "high"), ("Low", "low"), ("Volume", "volume")):
                    value = row.get(source)
                    if value not in (None, "", "N/A"):
                        bar[target] = float(value)
            except (TypeError, ValueError):
                continue
            bars.append(bar)
        if not bars:
            raise ProviderError(f"no usable bars for {symbol}")
        return bars


PROVIDERS = {"yahoo": YahooFinanceConnector, "stooq": StooqConnector, "akshare": AkShareConnector}


def get_price_provider(name: str) -> Any:
    provider = PROVIDERS.get(name.lower())
    if provider is None:
        raise ProviderError(f"unknown price provider: {name}")
    return provider()