"""Append-only recommendation ledger.

Recommendations are immutable once written. Outcomes are stored in a separate
append-only file so historical recommendations are never rewritten.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class RecommendationLedger:
    def __init__(self, directory: str | Path = "data/ledger") -> None:
        self.directory = Path(directory)
        self.recommendations_path = self.directory / "recommendations.jsonl"
        self.outcomes_path = self.directory / "outcomes.jsonl"

    def _append(self, path: Path, record: Mapping[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(dict(record), ensure_ascii=False, sort_keys=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def _load(self, path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        records: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                records.append(json.loads(line))
        return records

    def recommendations(self) -> list[dict[str, Any]]:
        return self._load(self.recommendations_path)

    def outcomes(self) -> list[dict[str, Any]]:
        return self._load(self.outcomes_path)

    def closed_ids(self) -> set[str]:
        return {outcome["rec_id"] for outcome in self.outcomes() if "rec_id" in outcome}

    def record(self, recommendation: Mapping[str, Any]) -> str:
        record = dict(recommendation)
        if not record.get("rec_id"):
            record["rec_id"] = self._new_id(record)
        record.setdefault("timestamp", _now())
        record.setdefault("status", "open")
        self._append(self.recommendations_path, record)
        return str(record["rec_id"])

    def record_many(self, recommendations: Iterable[Mapping[str, Any]]) -> list[str]:
        return [self.record(recommendation) for recommendation in recommendations]

    def record_outcome(self, outcome: Mapping[str, Any]) -> None:
        if "rec_id" not in outcome:
            raise ValueError("outcome requires rec_id")
        self._append(self.outcomes_path, outcome)

    def merged(self) -> list[dict[str, Any]]:
        outcomes = {outcome["rec_id"]: outcome for outcome in self.outcomes()}
        merged = []
        for recommendation in self.recommendations():
            item = dict(recommendation)
            if item.get("rec_id") in outcomes:
                item["outcome"] = outcomes[item["rec_id"]]
                item["status"] = "closed"
            merged.append(item)
        return merged

    def open_recommendations(self) -> list[dict[str, Any]]:
        closed = self.closed_ids()
        return [
            recommendation
            for recommendation in self.recommendations()
            if recommendation.get("actionable", False) and recommendation.get("rec_id") not in closed
        ]

    def _new_id(self, record: Mapping[str, Any]) -> str:
        digest = hashlib.sha1(
            json.dumps(
                {
                    "timestamp": record.get("timestamp") or _now(),
                    "ticker": record.get("ticker"),
                    "direction": record.get("direction"),
                    "dataset_id": record.get("dataset_id"),
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()[:8]
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        return f"REC-{stamp}-{digest}"