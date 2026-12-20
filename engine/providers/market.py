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


class EastmoneyConnector:
    """Eastmoney (东方财富) daily kline adapter, no extra dependency."""

    KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"

    def __init__(self, fetcher=fetch_json) -> None:
        self.fetcher = fetcher

    @staticmethod
    def secid(symbol: str) -> str:
        market = "1" if symbol and symbol[0] in "569" else "0"
        return f"{market}.{symbol}"

    def price_history(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        adjust: str = "qfq",
    ) -> list[dict[str, Any]]:
        fqt = {"none": 0, "": 0, "qfq": 1, "hfq": 2}.get(adjust, 1)
        payload = self.fetcher(
            self.KLINE_URL,
            {
                "secid": self.secid(symbol),
                "fields1": "f1,f2,f3,f4,f5,f6",
                "fields2": "f51,f52,f53,f54,f55,f56",
                "klt": "101",
                "fqt": str(fqt),
                "beg": (start_date or "20200101").replace("-", ""),
                "end": (end_date or "20991231").replace("-", ""),
            },
        )
        if not isinstance(payload, Mapping):
            raise ProviderError("unexpected Eastmoney response")
        data = payload.get("data")
        if not isinstance(data, Mapping) or not isinstance(data.get("klines"), list):
            raise ProviderError(f"no klines for {symbol}")
        bars: list[dict[str, Any]] = []
        for raw in data["klines"]:
            parts = str(raw).split(",")
            if len(parts) < 6:
                continue
            try:
                bars.append(
                    {
                        "date": parts[0],
                        "open": float(parts[1]),
                        "close": float(parts[2]),
                        "high": float(parts[3]),
                        "low": float(parts[4]),
                        "volume": float(parts[5]),
                    }
                )
            except (TypeError, ValueError):
                continue
        if not bars:
            raise ProviderError(f"no usable bars for {symbol}")
        return bars


class SinaConnector:
    """Sina daily kline adapter for China ETFs/A-shares (no extra dependency)."""

    KLINE_URL = "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData"

    def __init__(self, fetcher=fetch_json) -> None:
        self.fetcher = fetcher

    @staticmethod
    def symbol(code: str) -> str:
        prefix = "sh" if code and code[0] in "569" else "sz"
        return f"{prefix}{code}"

    @staticmethod
    def _iso(value: str | None) -> str | None:
        if not value:
            return None
        text = str(value).strip()
        if len(text) == 8 and text.isdigit():
            return f"{text[:4]}-{text[4:6]}-{text[6:]}"
        return text[:10]

    def price_history(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        adjust: str = "qfq",
    ) -> list[dict[str, Any]]:
        payload = self.fetcher(
            self.KLINE_URL,
            {"symbol": self.symbol(symbol), "scale": "240", "ma": "no", "datalen": "1023"},
        )
        if not isinstance(payload, list):
            raise ProviderError(f"unexpected Sina response for {symbol}")
        start = self._iso(start_date)
        end = self._iso(end_date)
        bars: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, Mapping):
                continue
            date = str(item.get("day") or "")[:10]
            if not date or (start and date < start) or (end and date > end):
                continue
            try:
                bar = {
                    "date": date,
                    "open": float(item["open"]),
                    "high": float(item["high"]),
                    "low": float(item["low"]),
                    "close": float(item["close"]),
                }
            except (KeyError, TypeError, ValueError):
                continue
            if item.get("volume") not in (None, ""):
                try:
                    bar["volume"] = float(item["volume"])
                except (TypeError, ValueError):
                    pass
            bars.append(bar)
        if not bars:
            raise ProviderError(f"no usable Sina bars for {symbol}")
        return bars


PROVIDERS = {
    "yahoo": YahooFinanceConnector,
    "stooq": StooqConnector,
    "akshare": AkShareConnector,
    "eastmoney": EastmoneyConnector,
    "sina": SinaConnector,
}


def get_price_provider(name: str) -> Any:
    provider = PROVIDERS.get(name.lower())
    if provider is None:
        raise ProviderError(f"unknown price provider: {name}")
    return provider()