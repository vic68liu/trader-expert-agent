"""FRED connector. Requires FRED_API_KEY for live access."""

from __future__ import annotations

import os
from typing import Any, Iterable, Mapping

from .http import Fetcher, fetch_json
from .models import ProviderError, make_metric

FRED_OBSERVATIONS_URL = "https://api.stlouisfed.org/fred/series/observations"
YOY_PERIODS = {"monthly": 13, "quarterly": 5, "weekly": 53, "daily": 252, "annual": 2}
TRANSFORM_LIMITS = {"latest": 1, "change": 2}


class FredConnector:
    def __init__(self, api_key: str | None = None, fetcher: Fetcher = fetch_json) -> None:
        self.api_key = api_key or os.environ.get("FRED_API_KEY")
        self.fetcher = fetcher

    def _require_key(self) -> str:
        if not self.api_key:
            raise ProviderError("FRED_API_KEY is required for live FRED access")
        return self.api_key

    def observations(self, series_id: str, limit: int = 1) -> list[tuple[str, float]]:
        payload = self.fetcher(
            FRED_OBSERVATIONS_URL,
            {
                "series_id": series_id,
                "api_key": self._require_key(),
                "file_type": "json",
                "sort_order": "desc",
                "limit": limit,
            },
        )
        if not isinstance(payload, Mapping):
            raise ProviderError("unexpected FRED response")
        observations = payload.get("observations")
        if not isinstance(observations, list):
            raise ProviderError("FRED response has no observations")
        parsed: list[tuple[str, float]] = []
        for item in observations:
            if not isinstance(item, Mapping):
                continue
            raw = item.get("value")
            date = item.get("date")
            if raw in (None, ".", "") or not date:
                continue
            try:
                parsed.append((str(date), float(raw)))
            except (TypeError, ValueError):
                continue
        parsed.reverse()
        return parsed

    def history(self, series_id: str, limit: int = 60) -> list[float]:
        """Ascending numeric history (oldest first) for volatility/trend inputs."""
        return [value for _, value in self.observations(series_id, limit)]

    def metric(
        self,
        series_id: str,
        field: str,
        unit: str | None = None,
        frequency: str | None = "monthly",
        transform: str = "latest",
    ) -> dict[str, Any]:
        if transform not in TRANSFORM_LIMITS and transform != "yoy":
            raise ProviderError(f"unsupported transform: {transform}")
        if transform == "yoy":
            needed = YOY_PERIODS.get((frequency or "monthly").lower(), 13)
        else:
            needed = TRANSFORM_LIMITS[transform]
        observations = self.observations(series_id, needed)
        if transform == "yoy" and len(observations) < needed:
            raise ProviderError(f"not enough observations for yoy on {series_id}")
        if not observations:
            raise ProviderError(f"no observations for {series_id}")
        latest_date, latest_value = observations[-1]
        derivation = None
        if transform == "latest":
            value = latest_value
        elif transform == "change":
            if len(observations) < 2:
                raise ProviderError(f"not enough observations for change on {series_id}")
            base_date, base = observations[-2]
            value = latest_value - base
            derivation = {
                "source_series": series_id,
                "current_value": latest_value,
                "previous_value": base,
                "previous_date": base_date,
                "formula": "current - previous",
                "periods": 1,
                "calculation_status": "VERIFIED",
            }
        else:
            base_date, base = observations[-needed]
            value = None if base == 0 else (latest_value / base - 1.0) * 100.0
            derivation = {
                "source_series": series_id,
                "current_value": latest_value,
                "previous_value": base,
                "previous_date": base_date,
                "formula": "(current / previous - 1) * 100",
                "periods": needed,
                "calculation_status": "VERIFIED",
            }
        return {
            "field": field,
            "metric": make_metric(value, latest_date, "FRED", unit, frequency, derivation=derivation),
        }

    def collect(self, specs: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
        entries = []
        for spec in specs:
            series_id = str(spec.get("id") or spec.get("series_id") or "").strip()
            field = str(spec.get("field") or "").strip()
            if not series_id or not field:
                raise ProviderError("FRED spec requires 'id' and 'field'")
            entries.append(
                self.metric(
                    series_id,
                    field,
                    spec.get("unit"),
                    spec.get("frequency", "monthly"),
                    str(spec.get("transform", "latest")),
                )
            )
        return entries