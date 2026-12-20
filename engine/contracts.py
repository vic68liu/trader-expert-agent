"""Shared data contracts and helpers for FTEA agents.

Missing data is represented as ``None`` and never silently converted to zero.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence

DIRECTION_POSITIVE = "positive"
DIRECTION_NEUTRAL = "neutral"
DIRECTION_NEGATIVE = "negative"
DIRECTION_MIXED = "mixed"

DIRECTION_SCORE = {
    DIRECTION_POSITIVE: 1.0,
    DIRECTION_NEUTRAL: 0.0,
    DIRECTION_MIXED: 0.0,
    DIRECTION_NEGATIVE: -1.0,
}

STATUS_COMPLETED = "completed"
STATUS_PARTIAL = "partial"
STATUS_INSUFFICIENT = "insufficient_data"


def parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str) or not value:
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def to_iso(value: Any) -> str | None:
    parsed = parse_datetime(value)
    if parsed is None:
        return value if isinstance(value, str) else None
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class Metric:
    value: float | int | bool | str | None
    found: bool = True
    path: str | None = None
    observation_date: str | None = None
    release_date: str | None = None
    source: str | None = None
    unit: str | None = None
    frequency: str | None = None

    @property
    def missing(self) -> bool:
        return not self.found or self.value is None

    def number(self) -> float | None:
        if isinstance(self.value, bool) or self.value is None:
            return None
        if isinstance(self.value, (int, float)):
            return float(self.value)
        try:
            return float(self.value)
        except (TypeError, ValueError):
            return None

    def age_days(self, now: Any | None = None) -> float | None:
        observed = parse_datetime(self.observation_date)
        reference = parse_datetime(now) or datetime.now(timezone.utc)
        if observed is None:
            return None
        return (reference - observed).total_seconds() / 86400.0


def read_metric(root: Mapping[str, Any] | None, path: str) -> Metric:
    node: Any = root
    for part in path.split("."):
        if not isinstance(node, Mapping) or part not in node:
            return Metric(value=None, found=False, path=path)
        node = node[part]
    if node is None:
        return Metric(value=None, found=True, path=path)
    if isinstance(node, Mapping) and "value" in node:
        return Metric(
            value=node.get("value"),
            found=True,
            path=path,
            observation_date=node.get("observation_date"),
            release_date=node.get("release_date"),
            source=node.get("source"),
            unit=node.get("unit"),
            frequency=node.get("frequency"),
        )
    if isinstance(node, (int, float, str, bool)):
        return Metric(value=node, found=True, path=path)
    return Metric(value=None, found=True, path=path)


def read_values(root: Mapping[str, Any] | None, path: str) -> list[float]:
    node: Any = root
    for part in path.split("."):
        if not isinstance(node, Mapping) or part not in node:
            return []
        node = node[part]
    if not isinstance(node, Sequence) or isinstance(node, (str, bytes)):
        return []
    out: list[float] = []
    for item in node:
        if isinstance(item, Mapping):
            item = item.get("value")
        if isinstance(item, bool) or item is None:
            continue
        if isinstance(item, (int, float)):
            out.append(float(item))
    return out


def direction_score(direction: str | None) -> float:
    return DIRECTION_SCORE.get(direction or DIRECTION_NEUTRAL, 0.0)


def strength_label(score: float) -> str:
    if score >= 0.6:
        return "strong_bullish"
    if score >= 0.15:
        return "bullish"
    if score <= -0.6:
        return "strong_bearish"
    if score <= -0.15:
        return "bearish"
    return "neutral"


def percentile(values: Sequence[float], pct: float) -> float | None:
    clean = sorted(v for v in values if v is not None)
    if not clean:
        return None
    if pct <= 0:
        return clean[0]
    if pct >= 100:
        return clean[-1]
    position = (len(clean) - 1) * pct / 100.0
    lower = int(position)
    upper = min(lower + 1, len(clean) - 1)
    fraction = position - lower
    return clean[lower] + (clean[upper] - clean[lower]) * fraction


def mean(values: Iterable[float]) -> float | None:
    clean = [v for v in values if v is not None]
    return sum(clean) / len(clean) if clean else None


def pct_change(values: Sequence[float]) -> float | None:
    if len(values) < 2 or values[0] == 0:
        return None
    return (values[-1] / values[0] - 1.0) * 100.0


def last(values: Sequence[float]) -> float | None:
    return values[-1] if values else None


@dataclass
class AgentReport:
    agent: str
    status: str = STATUS_COMPLETED
    as_of: str | None = None
    findings: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    confidence: float | None = None
    data_quality: str = "verified"
    limitations: list[str] = field(default_factory=list)
    watch_indicators: list[str] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    observations: list[dict[str, Any]] = field(default_factory=list)
    data_sources: list[dict[str, Any]] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        report: dict[str, Any] = {
            "agent": self.agent,
            "status": self.status,
            "as_of": self.as_of,
            "findings": self.findings,
            "risks": self.risks,
            "confidence": self.confidence,
            "data_quality": self.data_quality,
            "limitations": self.limitations,
            "watch_indicators": self.watch_indicators,
            "evidence": self.evidence,
            "observations": self.observations,
            "data_sources": self.data_sources,
        }
        report.update(self.extra)
        return report


def new_report(
    agent: str,
    snapshot: Mapping[str, Any] | None = None,
    status: str = STATUS_COMPLETED,
) -> AgentReport:
    as_of = to_iso(snapshot.get("timestamp")) if isinstance(snapshot, Mapping) else None
    return AgentReport(agent=agent, status=status, as_of=as_of)


def add_evidence(
    report: AgentReport,
    claim: str,
    metric: Metric | None = None,
    calculation: str | None = None,
    source: str | None = None,
    observation_date: str | None = None,
) -> None:
    entry: dict[str, Any] = {"claim": claim}
    if metric is not None:
        entry["data_reference"] = metric.path
        entry["value"] = metric.value
        entry["unit"] = metric.unit
        entry["observation_date"] = to_iso(metric.observation_date)
        entry["source"] = metric.source
    if calculation:
        entry["calculation"] = calculation
    if source:
        entry["source"] = source
    if observation_date:
        entry["observation_date"] = to_iso(observation_date)
    report.evidence.append(entry)


def add_observation(report: AgentReport, metric: Metric) -> None:
    if not metric.found:
        return
    report.observations.append(
        {
            "field": metric.path,
            "value": metric.value,
            "unit": metric.unit,
            "frequency": metric.frequency,
            "observation_date": to_iso(metric.observation_date),
            "release_date": to_iso(metric.release_date),
            "source": metric.source,
        }
    )


def completeness(paths: Sequence[str], snapshot: Mapping[str, Any]) -> float:
    if not paths:
        return 1.0
    present = sum(1 for path in paths if not read_metric(snapshot, path).missing)
    return present / len(paths)