"""Optional AkShare connector for China market data.

AkShare is an optional dependency; importing this module does not require it.
"""

from __future__ import annotations

from typing import Any

from .models import ProviderError

COLUMN_MAP = {
    "日期": "date",
    "开盘": "open",
    "收盘": "close",
    "最高": "high",
    "最低": "low",
    "成交量": "volume",
}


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

    def price_history(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        adjust: str = "qfq",
    ) -> list[dict[str, Any]]:
        ak = self._load()
        try:
            frame = ak.stock_zh_a_hist(
                symbol=symbol,
                period="daily",
                start_date=start_date,
                end_date=end_date,
                adjust=adjust,
            )
        except Exception as exc:  # akshare raises varied exception types
            raise ProviderError(f"AkShare request failed for {symbol}: {exc}") from exc
        bars: list[dict[str, Any]] = []
        for _, row in frame.iterrows():
            bar: dict[str, Any] = {}
            for source, target in COLUMN_MAP.items():
                value = row.get(source)
                if value is None:
                    continue
                bar[target] = str(value) if target == "date" else float(value)
            if "date" in bar and "close" in bar:
                bars.append(bar)
        return bars