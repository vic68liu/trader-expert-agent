"""Instrument identity resolution from a local instrument master."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

DEFAULT_MASTER = Path(__file__).resolve().parents[1] / "config" / "instruments.json"


def load_master(path: str | Path | None = None) -> dict[str, dict[str, Any]]:
    target = Path(path) if path else DEFAULT_MASTER
    if not target.exists():
        return {}
    with target.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return {str(key): dict(value) for key, value in data.items() if isinstance(value, Mapping)}


def infer_exchange(ticker: str) -> str:
    if ticker[:1] in ("5", "6", "9"):
        return "SSE"
    if ticker[:1] in ("0", "1", "2", "3"):
        return "SZSE"
    return "unknown"


def identify(ticker: str, master: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any]:
    master = master if master is not None else load_master()
    profile = master.get(ticker)
    if profile:
        return {
            "ticker": ticker,
            "exchange": profile.get("exchange") or infer_exchange(ticker),
            "official_name": profile.get("official_name"),
            "instrument_type": profile.get("instrument_type"),
            "currency": profile.get("currency"),
            "underlying_index": profile.get("underlying_index"),
            "aum": profile.get("aum"),
            "expense_ratio": profile.get("expense_ratio"),
            "tracking_error": profile.get("tracking_error"),
            "identity_source": profile.get("source"),
            "identity_status": "VERIFIED",
        }
    return {
        "ticker": ticker,
        "exchange": infer_exchange(ticker),
        "official_name": None,
        "instrument_type": None,
        "currency": None,
        "underlying_index": None,
        "aum": None,
        "expense_ratio": None,
        "tracking_error": None,
        "identity_source": None,
        "identity_status": "UNVERIFIED",
    }