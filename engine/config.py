"""Configuration for the FTEA engine.

Defaults live in code; optional JSON files in ``config/`` may override them.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

DEFAULT_WEIGHTS = {
    "macro": 0.20,
    "liquidity": 0.20,
    "bond": 0.15,
    "equity": 0.25,
    "technical": 0.20,
}

DEFAULT_THRESHOLDS = {
    "strong_buy": 0.60,
    "buy": 0.25,
    "sell": -0.25,
    "strong_sell": -0.60,
}

DEFAULT_RISK_LIMITS = {
    "max_position_pct": 0.10,
    "max_sector_pct": 0.30,
    "max_drawdown_pct": 0.20,
    "max_portfolio_leverage": 1.0,
    "risk_per_trade": 0.01,
    "max_correlation": 0.85,
    "max_currency_pct": 0.50,
}

DEFAULT_DATA_LIMITS = {
    "max_staleness_days": {
        "daily": 5,
        "weekly": 14,
        "monthly": 60,
        "quarterly": 200,
        "annual": 400,
        "event": 7,
    },
    "min_completeness": 0.60,
    "min_quality_score": 0.60,
    "quality_weights": {
        "completeness": 0.30,
        "freshness": 0.25,
        "source": 0.20,
        "calculation": 0.15,
        "timestamp": 0.10,
    },
}


@dataclass
class EngineConfig:
    weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    thresholds: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_THRESHOLDS))
    risk_limits: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_RISK_LIMITS))
    data_limits: dict[str, Any] = field(default_factory=lambda: json.loads(json.dumps(DEFAULT_DATA_LIMITS)))
    reference_now: str | None = field(default_factory=lambda: os.environ.get("FTEA_REFERENCE_NOW"))

    def normalized_weights(self) -> dict[str, float]:
        total = sum(self.weights.values())
        if total <= 0:
            return dict(DEFAULT_WEIGHTS)
        return {key: value / total for key, value in self.weights.items()}


def _merge(base: dict[str, Any], override: Mapping[str, Any] | None) -> dict[str, Any]:
    merged = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), Mapping):
            merged[key] = _merge(dict(merged[key]), value)
        else:
            merged[key] = value
    return merged


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_config(config_dir: str | Path | None = None) -> EngineConfig:
    config = EngineConfig()
    if config_dir is None:
        return config
    directory = Path(config_dir)
    scoring = _load_json(directory / "scoring.json")
    risk = _load_json(directory / "risk.json")
    if "weights" in scoring:
        config.weights = _merge(DEFAULT_WEIGHTS, scoring["weights"])
    if "thresholds" in scoring:
        config.thresholds = _merge(DEFAULT_THRESHOLDS, scoring["thresholds"])
    if "risk_limits" in risk:
        config.risk_limits = _merge(DEFAULT_RISK_LIMITS, risk["risk_limits"])
    if "data_limits" in risk:
        config.data_limits = _merge(config.data_limits, risk["data_limits"])
    return config