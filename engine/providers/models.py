"""Provider primitives shared by all connectors."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

FREQUENCIES = {"daily", "weekly", "monthly", "quarterly", "annual", "event"}


class ProviderError(RuntimeError):
    pass


def to_iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    text = str(value).strip()
    if not text:
        return None
    if len(text) == 10:
        return f"{text}T00:00:00Z"
    return text.replace(" ", "T") + ("" if text.endswith("Z") or "+" in text else "Z")


def make_metric(
    value: Any,
    observation_date: Any,
    source: str,
    unit: str | None,
    frequency: str | None,
    release_date: Any | None = None,
    derivation: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if frequency is not None and frequency not in FREQUENCIES:
        raise ProviderError(f"invalid frequency: {frequency}")
    number: float | None
    if value is None or value == "" or value == ".":
        number = None
    else:
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ProviderError(f"non-numeric metric value: {value!r}") from exc
    metric = {
        "value": number,
        "observation_date": to_iso(observation_date),
        "release_date": to_iso(release_date) if release_date is not None else to_iso(observation_date),
        "source": source,
        "unit": unit,
        "frequency": frequency,
    }
    if derivation is not None:
        metric["derivation"] = dict(derivation)
    return metric


def normalize_field(field: str) -> list[str]:
    if not field or not isinstance(field, str):
        raise ProviderError("metric field must be a non-empty string")
    parts = field.split(".")
    if parts[0] == "data":
        parts = parts[1:]
    if len(parts) < 2:
        raise ProviderError(f"metric field must include a section, got {field!r}")
    section = parts[0]
    if section not in {"macro", "bonds", "liquidity", "commodities"}:
        raise ProviderError(f"unsupported metric section {section!r}")
    return parts