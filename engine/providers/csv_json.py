"""Import metrics and price history from CSV or JSON files."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Mapping

from .models import ProviderError, make_metric

REQUIRED_METRIC_COLUMNS = {"field", "value"}
PRICE_COLUMNS = {"date", "close"}


def _read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_long_records(path: str | Path) -> list[dict[str, Any]]:
    file_path = Path(path)
    if not file_path.exists():
        raise ProviderError(f"file not found: {file_path}")
    if file_path.suffix.lower() == ".json":
        document = _read_json(file_path)
        if isinstance(document, list):
            return [dict(item) for item in document if isinstance(item, Mapping)]
        if isinstance(document, Mapping) and isinstance(document.get("metrics"), list):
            return [dict(item) for item in document["metrics"] if isinstance(item, Mapping)]
        raise ProviderError("JSON metrics file must be a list or contain a 'metrics' list")
    with file_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not REQUIRED_METRIC_COLUMNS.issubset({name.strip() for name in (reader.fieldnames or [])}):
            raise ProviderError("CSV metrics require at least 'field' and 'value' columns")
        return [dict(row) for row in reader]


def parse_metric_record(record: Mapping[str, Any], default_source: str = "csv") -> tuple[str, dict[str, Any]]:
    field = str(record.get("field") or "").strip()
    if not field:
        raise ProviderError("record is missing 'field'")
    date = record.get("observation_date") or record.get("date")
    if not date:
        raise ProviderError(f"record for {field} is missing an observation date")
    metric = make_metric(
        record.get("value"),
        date,
        str(record.get("source") or default_source),
        record.get("unit"),
        record.get("frequency") or "daily",
        record.get("release_date"),
    )
    return field, metric


def metrics_from_records(records: list[Mapping[str, Any]], default_source: str = "csv") -> list[dict[str, Any]]:
    entries = []
    for record in records:
        field, metric = parse_metric_record(record, default_source)
        entries.append({"field": field, "metric": metric})
    return entries


def load_price_csv(path: str | Path) -> list[dict[str, Any]]:
    file_path = Path(path)
    if not file_path.exists():
        raise ProviderError(f"file not found: {file_path}")
    bars: list[dict[str, Any]] = []
    with file_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = {name.strip() for name in (reader.fieldnames or [])}
        if not PRICE_COLUMNS.issubset(columns):
            raise ProviderError("price CSV requires at least 'date' and 'close' columns")
        for row in reader:
            bar: dict[str, Any] = {"date": str(row.get("date") or "").strip()}
            for field in ("open", "high", "low", "close", "volume"):
                raw = row.get(field)
                if raw in (None, ""):
                    continue
                try:
                    bar[field] = float(raw)
                except (TypeError, ValueError) as exc:
                    raise ProviderError(f"non-numeric {field} in price CSV: {raw!r}") from exc
            if not bar["date"] or "close" not in bar:
                raise ProviderError("price CSV row is missing date or close")
            bars.append(bar)
    return bars


def import_file(path: str | Path) -> dict[str, Any]:
    """Load a full JSON snapshot document or a metrics list/CSV."""
    file_path = Path(path)
    if file_path.suffix.lower() == ".json":
        document = _read_json(file_path)
        if isinstance(document, Mapping) and "data" in document:
            return dict(document)
        if isinstance(document, Mapping) and "metrics" in document:
            return dict(document)
    return {"metrics": load_long_records(file_path)}