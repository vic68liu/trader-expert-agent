"""Multidimensional data-quality validation and the data-integrity gate."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping

from .config import EngineConfig
from .contracts import Metric, parse_datetime, read_metric, to_iso

CRITICAL = "critical"
MAJOR = "major"
MINOR = "minor"

GATE_PASS = "PASS"
GATE_CONDITIONAL = "CONDITIONAL"
GATE_FAIL = "FAIL"
GATE_PARTIAL = GATE_CONDITIONAL  # backward-compatible alias

REQUIRED_PATHS = [
    "data.macro.us_cpi_yoy",
    "data.macro.us_gdp_growth",
    "data.macro.us_unemployment",
    "data.macro.fed_funds_rate",
    "data.bonds.us_2y_yield",
    "data.bonds.us_10y_yield",
    "data.bonds.us_30y_yield",
    "data.liquidity.usd_broad_index",
    "data.liquidity.fed_balance_sheet",
    "data.equities",
    "data.commodities.gold",
    "data.commodities.oil",
]


@dataclass
class Issue:
    code: str
    severity: str
    message: str
    field: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "severity": self.severity, "message": self.message, "field": self.field}


DERIVED_FIELDS = ("data.macro.us_gdp_growth", "data.macro.us_cpi_yoy", "data.macro.us_core_pce_yoy")


@dataclass
class ValidationResult:
    status: str
    gate: str
    completeness: float
    quality_score: float = 0.0
    components: dict[str, float] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    stale_fields: list[str] = field(default_factory=list)
    derivation_checks: list[dict[str, Any]] = field(default_factory=list)
    timestamp_alignment_status: str = "VERIFIED"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "gate": self.gate,
            "completeness": round(self.completeness, 4),
            "quality_score": round(self.quality_score, 4),
            "components": {key: round(value, 4) for key, value in self.components.items()},
            "structural_completeness": round(self.completeness, 4),
            "source_validity": round(self.components.get("source", 0.0), 4),
            "calculation_validity": round(self.components.get("calculation", 0.0), 4),
            "freshness": round(self.components.get("freshness", 0.0), 4),
            "timestamp_alignment_status": self.timestamp_alignment_status,
            "derivation_checks": self.derivation_checks,
            "issues": [issue.to_dict() for issue in self.issues],
            "missing_fields": self.missing_fields,
            "stale_fields": self.stale_fields,
        }

    def has_critical(self) -> bool:
        return any(issue.severity == CRITICAL for issue in self.issues)

    def has_major(self) -> bool:
        return any(issue.severity == MAJOR for issue in self.issues)


def _staleness_limit(frequency: str | None, config: EngineConfig) -> int:
    limits = config.data_limits.get("max_staleness_days", {})
    return int(limits.get(frequency or "daily", 5))


def _metric_age(metric: Metric, now: datetime) -> float | None:
    observed = parse_datetime(metric.observation_date)
    if observed is None:
        return None
    return (now - observed).total_seconds() / 86400.0


def _check_metric(path: str, metric: Metric, now: datetime, config: EngineConfig, result: ValidationResult) -> None:
    if metric.missing:
        result.missing_fields.append(path)
        return
    if metric.value == 0:
        result.issues.append(
            Issue("suspicious_zero", MAJOR, f"{path} is 0; zero is usually a placeholder, not an observation", path)
        )
    age = _metric_age(metric, now)
    if age is None:
        result.issues.append(
            Issue("missing_observation_date", MAJOR, f"{path} has no observation date", path)
        )
        return
    limit = _staleness_limit(metric.frequency, config)
    if age > limit:
        result.stale_fields.append(path)
        result.issues.append(Issue("stale_data", MAJOR, f"{path} is {age:.1f} days old (limit {limit})", path))
    if parse_datetime(metric.observation_date) and parse_datetime(metric.observation_date) > now:  # type: ignore[operator]
        result.issues.append(Issue("future_observation", CRITICAL, f"{path} is in the future", path))


def _equities_metrics(snapshot: Mapping[str, Any], reference: datetime, config: EngineConfig, result: ValidationResult) -> tuple[bool, bool, bool, bool]:
    data = snapshot.get("data")
    equities = data.get("equities") if isinstance(data, Mapping) else None
    if not isinstance(equities, list) or not equities:
        result.missing_fields.append("data.equities")
        return False, False, False, False
    prices = []
    sources = []
    dates = []
    for item in equities:
        if not isinstance(item, Mapping):
            continue
        price = item.get("price")
        if isinstance(price, Mapping):
            if isinstance(price.get("value"), (int, float)) and not isinstance(price.get("value"), bool):
                prices.append(float(price["value"]))
            if price.get("source"):
                sources.append(price["source"])
            if price.get("observation_date"):
                dates.append(price["observation_date"])
        elif isinstance(price, (int, float)) and not isinstance(price, bool):
            prices.append(float(price))
    if not prices:
        result.missing_fields.append("data.equities")
        result.issues.append(Issue("missing_equity_price", MAJOR, "no usable equity prices", "data.equities"))
        return False, False, False, False
    fresh = True
    for date in dates:
        age = (reference - parse_datetime(date)).total_seconds() / 86400.0 if parse_datetime(date) else None
        if age is not None and age > _staleness_limit("daily", config):
            fresh = False
            result.stale_fields.append("data.equities")
            break
    return True, bool(sources), fresh, bool(dates)


def _quality_score(config: EngineConfig, components: Mapping[str, float]) -> float:
    weights = config.data_limits.get("quality_weights", {})
    return sum(float(weights.get(key, 0.0)) * float(value) for key, value in components.items())


def validate_snapshot(
    snapshot: Mapping[str, Any],
    config: EngineConfig | None = None,
    now: Any | None = None,
) -> ValidationResult:
    config = config or EngineConfig()
    reference = parse_datetime(now) or parse_datetime(config.reference_now) or datetime.now(timezone.utc)
    result = ValidationResult(status="", gate="", completeness=0.0)

    if not isinstance(snapshot, Mapping):
        result.status = "insufficient"
        result.gate = GATE_FAIL
        result.issues.append(Issue("invalid_snapshot", CRITICAL, "snapshot is not an object"))
        return result

    for key in ("dataset_id", "timestamp", "data"):
        if not snapshot.get(key):
            result.issues.append(Issue("missing_metadata", CRITICAL, f"missing {key}", key))

    observed_at = parse_datetime(snapshot.get("timestamp"))
    if observed_at is None:
        result.issues.append(Issue("invalid_timestamp", CRITICAL, "invalid snapshot timestamp", "timestamp"))
    elif observed_at > reference:
        result.issues.append(Issue("future_snapshot", CRITICAL, "snapshot timestamp is in the future", "timestamp"))

    present = 0
    source_ok = 0
    fresh_ok = 0
    date_ok = 0
    calc_penalty = 0.0
    daily_dates: list[datetime] = []

    for path in REQUIRED_PATHS:
        if path == "data.equities":
            is_present, has_source, fresh, has_date = _equities_metrics(snapshot, reference, config, result)
            present += int(is_present)
            source_ok += int(has_source)
            fresh_ok += int(fresh and is_present)
            date_ok += int(has_date and is_present)
            data = snapshot.get("data") if isinstance(snapshot.get("data"), Mapping) else {}
            for item in data.get("equities", []) if isinstance(data, Mapping) else []:
                price = item.get("price") if isinstance(item, Mapping) else None
                parsed = parse_datetime(price.get("observation_date")) if isinstance(price, Mapping) else None
                if parsed is not None:
                    daily_dates.append(parsed)
            continue
        metric = read_metric(snapshot, path)
        if metric.missing:
            result.missing_fields.append(path)
            continue
        present += 1
        _check_metric(path, metric, reference, config, result)
        if metric.source:
            source_ok += 1
        if metric.value == 0:
            calc_penalty += 0.2
        parsed_date = parse_datetime(metric.observation_date)
        if parsed_date is not None:
            date_ok += 1
            if observed_at is not None and parsed_date > observed_at:
                result.issues.append(
                    Issue("observation_after_cutoff", MAJOR, f"{path} observation is after the snapshot cutoff", path)
                )
            if metric.frequency in ("daily", "event"):
                daily_dates.append(parsed_date)
        else:
            calc_penalty += 0.1
        age = _metric_age(metric, reference)
        if age is not None and age <= _staleness_limit(metric.frequency, config):
            fresh_ok += 1

    def _raw(path: str) -> Mapping[str, Any] | None:
        node: Any = snapshot
        for part in path.split("."):
            if not isinstance(node, Mapping) or part not in node:
                return None
            node = node[part]
        return node if isinstance(node, Mapping) else None

    for path in DERIVED_FIELDS:
        raw = _raw(path)
        if raw is None or raw.get("value") is None:
            continue
        derivation = raw.get("derivation") if isinstance(raw.get("derivation"), Mapping) else None
        status = "MISSING"
        expected = None
        formula = derivation.get("formula") if derivation else None
        if derivation:
            current = derivation.get("current_value")
            previous = derivation.get("previous_value")
            if isinstance(current, (int, float)) and isinstance(previous, (int, float)) and previous != 0:
                if formula and "current - previous" in formula:
                    expected = current - previous
                elif formula and "current / previous" in formula:
                    expected = (current / previous - 1.0) * 100.0
                if expected is not None and abs(float(raw["value"]) - expected) <= 0.05:
                    status = "VERIFIED"
                else:
                    status = "MISMATCH"
            source_series = derivation.get("source_series")
            periods = derivation.get("periods")
        else:
            source_series = None
            periods = None
        result.derivation_checks.append(
            {
                "field": path,
                "source_series": source_series,
                "formula": formula,
                "periods": periods,
                "expected": None if expected is None else round(expected, 4),
                "actual": raw.get("value"),
                "status": status,
            }
        )
        if status != "VERIFIED":
            calc_penalty += 0.3
            result.issues.append(
                Issue("derivation_unverified", MAJOR, f"derived macro value {path} has no verified derivation ({status})", path)
            )

    total = len(REQUIRED_PATHS)
    result.completeness = present / total
    timestamp_component = date_ok / total
    if daily_dates:
        spread_days = (max(daily_dates) - min(daily_dates)).total_seconds() / 86400.0
        if spread_days > _staleness_limit("daily", config):
            timestamp_component = max(0.0, timestamp_component - 0.2)
            result.issues.append(
                Issue(
                    "timestamp_inconsistency",
                    MAJOR,
                    f"daily observations span {spread_days:.1f} days; do not present them as simultaneous",
                )
            )
    components = {
        "completeness": result.completeness,
        "freshness": fresh_ok / total,
        "source": source_ok / total,
        "calculation": max(0.0, 1.0 - calc_penalty),
        "timestamp": timestamp_component,
    }
    result.components = components
    result.quality_score = _quality_score(config, components)

    data = snapshot.get("data") if isinstance(snapshot.get("data"), Mapping) else {}
    equities = data.get("equities") if isinstance(data, Mapping) else []
    if isinstance(equities, list):
        tickers = [item.get("ticker") for item in equities if isinstance(item, Mapping)]
        duplicates = {ticker for ticker in tickers if ticker and tickers.count(ticker) > 1}
        for ticker in sorted(duplicates):
            result.issues.append(Issue("duplicate_record", MINOR, f"duplicate equity record for {ticker}", "data.equities"))

    min_completeness = float(config.data_limits.get("min_completeness", 0.60))
    min_quality = float(config.data_limits.get("min_quality_score", 0.60))
    if result.completeness < min_completeness:
        result.issues.append(
            Issue("low_completeness", CRITICAL, f"data completeness {result.completeness:.0%} below minimum {min_completeness:.0%}")
        )

    result.timestamp_alignment_status = (
        "UNVERIFIED"
        if any(issue.code in ("timestamp_inconsistency", "future_observation", "observation_after_cutoff") for issue in result.issues)
        else "VERIFIED"
    )
    has_missing = bool(result.missing_fields)
    has_stale = bool(result.stale_fields)
    if result.has_critical() or result.completeness < min_completeness or result.quality_score < min_quality:
        result.gate = GATE_FAIL
        result.status = "insufficient"
    elif has_missing or has_stale or result.has_major() or result.quality_score < 0.80:
        result.gate = GATE_CONDITIONAL
        result.status = "partial"
    else:
        result.gate = GATE_PASS
        result.status = "verified"
    return result


def data_gate(validation: ValidationResult) -> str:
    return validation.gate


def validation_as_of(snapshot: Mapping[str, Any]) -> str | None:
    return to_iso(snapshot.get("timestamp"))