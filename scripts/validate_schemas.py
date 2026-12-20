"""Validate data contracts and a live pipeline result against the JSON schemas.

Run: python scripts/validate_schemas.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    import jsonschema
    from referencing import Registry, Resource
except ImportError:
    print("jsonschema is required: pip install -e '.[dev]'", file=sys.stderr)
    raise SystemExit(2)

from engine.orchestration.pipeline import run_from_files

SCHEMAS = ROOT / "schemas"
SAMPLES = ROOT / "data" / "samples"


def load(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def main() -> int:
    snapshot_schema = load(SCHEMAS / "market-snapshot.schema.json")
    common_schema = load(SCHEMAS / "common-agent-output.schema.json")
    decision_schema = load(SCHEMAS / "decision.schema.json")

    for name, schema in (
        ("market-snapshot", snapshot_schema),
        ("common-agent-output", common_schema),
        ("decision", decision_schema),
    ):
        jsonschema.Draft202012Validator.check_schema(schema)
        print(f"schema valid: {name}")

    sample = load(SAMPLES / "market_snapshot_sample.json")
    jsonschema.Draft202012Validator(snapshot_schema).validate(sample)
    print("sample snapshot valid")

    result = run_from_files(
        str(SAMPLES / "market_snapshot_sample.json"),
        str(SAMPLES / "portfolio_sample.json"),
        str(SAMPLES / "proposed_trade_sample.json"),
    )

    registry = Registry().with_resources(
        [
            (
                "https://trader-expert-agent/schemas/common-agent-output.schema.json",
                Resource.from_contents(common_schema),
            ),
            (
                "https://trader-expert-agent/schemas/decision.schema.json",
                Resource.from_contents(decision_schema),
            ),
        ]
    )
    jsonschema.Draft202012Validator(decision_schema, registry=registry).validate(result["decision"])
    print("decision valid")

    for agent, report in result["reports"].items():
        jsonschema.Draft202012Validator(common_schema).validate(report)
    print(f"agent reports valid ({len(result['reports'])})")
    print("schemas OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())