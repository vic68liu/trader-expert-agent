"""US Treasury Fiscal Data connector (Treasury General Account)."""

from __future__ import annotations

from typing import Any, Mapping

from .http import Fetcher, fetch_json
from .models import ProviderError, make_metric

FISCAL_DATA_URL = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/dts/operating_cash_balance"
TGA_ACCOUNT = "Treasury General Account (TGA) Closing Balance"


class TreasuryConnector:
    def __init__(self, fetcher: Fetcher = fetch_json) -> None:
        self.fetcher = fetcher

    def tga(self) -> dict[str, Any]:
        payload = self.fetcher(
            FISCAL_DATA_URL,
            {
                "filter": f"account_type:eq:{TGA_ACCOUNT}",
                "sort": "-record_date",
                "page[size]": 1,
            },
        )
        if not isinstance(payload, Mapping) or not isinstance(payload.get("data"), list) or not payload["data"]:
            raise ProviderError("unexpected Treasury Fiscal Data response")
        row = payload["data"][0]
        if not isinstance(row, Mapping):
            raise ProviderError("unexpected Treasury Fiscal Data row")
        value = row.get("close_today_bal") or row.get("open_today_bal") or row.get("value")
        date = row.get("record_date")
        return {
            "field": "data.liquidity.treasury_general_account",
            "metric": make_metric(value, date, "US Treasury Fiscal Data", "USD_millions", "daily"),
        }

    def collect(self) -> list[dict[str, Any]]:
        return [self.tga()]