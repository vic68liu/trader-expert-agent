"""Optional AkShare price connector (China ETFs and A-shares).

AkShare is an optional dependency; importing this module does not require it.
The module is injectable for tests.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .models import ProviderError

COLUMN_MAP = {
    "日期": "date",
    "时间": "date",
    "Date": "date",
    "开盘": "open",
    "Open": "open",
    "收盘": "close",
    "Close": "close",
    "最高": "high",
    "High": "high",
    "最低": "low",
    "Low": "low",
    "成交量": "volume",
    "Volume": "volume",
}

ETF_FUNCTIONS = ("fund_etf_hist_em", "stock_zh_a_hist")


def _iso_date(value: Any) -> str | None:
    text = str(value).strip()
    if not text:
        return None
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    if len(text) >= 10:
        try:
            return datetime.fromisoformat(text[:10]).date().isoformat()
        except ValueError:
            return text[:10]
    return text


class AkShareConnector:
    def __init__(self, module: Any | None = None) -> None:
        self._module = module

    def _load(self) -> Any:
        if self._module is not None:
            return self._module
        try:
            import akshare as ak  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ProviderError("akshare is not installed; run: pip install akshare") from exc
        self._module = ak
        return ak

    def _frame_to_bars(self, frame: Any) -> list[dict[str, Any]]:
        bars: list[dict[str, Any]] = []
        for _, row in frame.iterrows():
            bar: dict[str, Any] = {}
            for source, target in COLUMN_MAP.items():
                value = row.get(source)
                if value is None:
                    continue
                if target == "date":
                    parsed = _iso_date(value)
                    if parsed:
                        bar["date"] = parsed
                else:
                    try:
                        bar[target] = float(value)
                    except (TypeError, ValueError):
                        continue
            if "date" in bar and "close" in bar:
                bars.append(bar)
        return bars

    def price_history(
        self,
        symbol: str,
        start_date: str | date | None = None,
        end_date: str | date | None = None,
        adjust: str = "qfq",
    ) -> list[dict[str, Any]]:
        ak = self._load()
        start = (start_date or date(2020, 1, 1)).strftime("%Y%m%d") if not isinstance(start_date, str) else start_date.replace("-", "")
        end = (end_date or date.today()).strftime("%Y%m%d") if not isinstance(end_date, str) else end_date.replace("-", "")
        errors: list[str] = []
        for name in ETF_FUNCTIONS:
            function = getattr(ak, name, None)
            if function is None:
                continue
            try:
                frame = function(
                    symbol=symbol,
                    period="daily",
                    start_date=start,
                    end_date=end,
                    adjust=adjust,
                )
            except Exception as exc:  # akshare raises varied exception types
                errors.append(f"{name}: {exc}")
                continue
            bars = self._frame_to_bars(frame)
            if bars:
                return bars
            errors.append(f"{name}: empty frame")
        detail = "; ".join(errors) or "no supported AkShare price function"
        raise ProviderError(f"AkShare request failed for {symbol}: {detail}")