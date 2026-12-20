"""Data-quality validation and the data-integrity gate."""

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
GATE_PARTIAL = "PARTIAL"
GATE_FAIL = "FAIL"

REQUIRED_PATHS = [
    "data.macro.us_cpi_yoy",
    "data.macro.us_gdp_growth",
    "data.macro.us_unemployment",
    "data.macro.fed_funds_rate",
    "data.bonds.us_2y_yield",
    "data.bonds.us_10y_yield",
    "data.bonds.us_30y_yield",
    "data.liquidity.dxy",
    "data.liquidity.fed_balance_sheet",
    "data.equities",
    "data.commodities.gold",
    "data.commodities.oil",
]

PRICE_ONLY_CONTEXT = {"data.equities"}


@dataclass
class Issue:
    code: str
    severity: str
    message: str
    field: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "field": self.field,
        }


@dataclass
class ValidationResult:
    status: str
    gate: str
    completeness: float
    issues: list[Issue] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    stale_fields: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "gate": self.gate,
            "completeness": round(self.completeness, 4),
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


def _check_metric(
    path: str,
    metric: Metric,
    now: datetime,
    config: EngineConfig,
    result: ValidationResult,
) -> None:
    if metric.missing:
        result.missing_fields.append(path)
        return
    if metric.value == 0 and path not in PRICE_ONLY_CONTEXT:
        result.issues.append(
            Issue(
                code="suspicious_zero",
                severity=MAJOR,
                message=f"{path} is 0; zero is usually a placeholder, not a real observation",
                field=path,
            )
        )
    observed = parse_datetime(metric.observation_date)
    if observed is None:
        result.issues.append(
            Issue(
                code="missing_observation_date",
                severity=MAJOR,
                message=f"{path} has no observation date",
                field=path,
            )
        )
        return
    age = (now - observed).total_seconds() / 86400.0
    limit = _staleness_limit(metric.frequency, config)
    if age > limit:
        result.stale_fields.append(path)
        result.issues.append(
            Issue(
                code="stale_data",
                severity=MAJOR,
                message=f"{path} is {age:.1f} days old (limit {limit})",
                field=path,
            )
        )
    if observed > now:
        result.issues.append(
            Issue(
                code="future_observation",
                severity=CRITICAL,
                message=f"{path} observation date is in the future (look-ahead risk)",
                field=path,
            )
        )


def validate_snapshot(
    snapshot: Mapping[str, Any],
    config: EngineConfig | None = None,
    now: Any | None = None,
) -> ValidationResult:
    config = config or EngineConfig()
    reference = parse_datetime(now) or parse_datetime(config.reference_now) or datetime.now(timezone.utc)
    issues: list[Issue] = []
    result = ValidationResult(status="", gate="", completeness=0.0, issues=issues)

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
        result.issues.append(
            Issue("future_snapshot", CRITICAL, "snapshot timestamp is in the future", "timestamp")
        )

    present = 0
    for path in REQUIRED_PATHS:
        if path == "data.equities":
            equities = snapshot.get("data", {}).get("equities") if isinstance(snapshot.get("data"), Mapping) else None
            if isinstance(equities, list) and equities:
                present += 1
                prices = [
                    item.get("price", {}).get("value") if isinstance(item, Mapping) and isinstance(item.get("price"), Mapping) else None
                    for item in equities
                ]
                if all(price in (None, 0) for price in prices):
                    result.issues.append(
                        Issue("suspicious_zero", MAJOR, "all equity prices are null or zero", path)
                    )
            else:
                result.missing_fields.append(path)
            continue
        metric = read_metric(snapshot, path)
        if not metric.missing:
            present += 1
        _check_metric(path, metric, reference, config, result)

    result.completeness = present / len(REQUIRED_PATHS)

    data = snapshot.get("data") if isinstance(snapshot.get("data"), Mapping) else {}
    equities = data.get("equities") if isinstance(data, Mapping) else []
    if isinstance(equities, list):
        tickers = [item.get("ticker") for item in equities if isinstance(item, Mapping)]
        duplicates = {ticker for ticker in tickers if ticker and tickers.count(ticker) > 1}
        for ticker in sorted(duplicates):
            result.issues.append(
                Issue("duplicate_record", MINOR, f"duplicate equity record for {ticker}", "data.equities")
            )

    min_completeness = float(config.data_limits.get("min_completeness", 0.60))
    if result.completeness < min_completeness:
        result.issues.append(
            Issue(
                "low_completeness",
                CRITICAL,
                f"data completeness {result.completeness:.0%} below minimum {min_completeness:.0%}",
            )
        )

    if result.has_critical():
        result.gate = GATE_FAIL
        result.status = "insufficient"
    elif result.has_major() or result.completeness < 1.0:
        result.gate = GATE_PARTIAL
        result.status = "partial"
    else:
        result.gate = GATE_PASS
        result.status = "verified"
    return result


def data_gate(validation: ValidationResult) -> str:
    return validation.gate


def validation_as_of(snapshot: Mapping[str, Any]) -> str | None:
    return to_iso(snapshot.get("timestamp"))