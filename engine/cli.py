"""Command-line interface for the FTEA engine."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import load_config
from .orchestration.pipeline import run_analysis, run_from_files
from .validation import validate_snapshot

SAMPLE_DIR = Path("data") / "samples"


def _read_json(path: str) -> dict:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _write(text: str, path: str | None) -> None:
    if path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"wrote {target}")
    else:
        print(text)


def cmd_validate(args: argparse.Namespace) -> int:
    snapshot = _read_json(args.snapshot)
    result = validate_snapshot(snapshot, load_config(args.config))
    print(json.dumps(result.to_dict(), indent=2))
    return 0 if result.gate != "FAIL" else 1


def cmd_analyze(args: argparse.Namespace) -> int:
    result = run_from_files(args.snapshot, args.portfolio, args.trade, args.config)
    decision = result["decision"]
    if args.verbose:
        print(json.dumps(result, indent=2, default=str))
    else:
        print(f"Decision: {decision['decision']}  regime={decision['market_regime']}  score={decision['score']:+.3f}")
        print(f"data_gate={decision['data_gate']} risk_gate={decision['risk_gate']} audit_gate={decision['audit_gate']}")
        for reason in decision["reasoning_summary"]:
            print(f"- {reason}")
    if args.out:
        _write(result["markdown"], args.out)
    if args.json:
        _write(json.dumps(result, indent=2, default=str), args.json)
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    snapshot_path = SAMPLE_DIR / "market_snapshot_sample.json"
    portfolio_path = SAMPLE_DIR / "portfolio_sample.json"
    trade_path = SAMPLE_DIR / "proposed_trade_sample.json"
    if not snapshot_path.exists():
        print("sample data missing; run: python data/samples/generate_sample.py", file=sys.stderr)
        return 2
    result = run_from_files(str(snapshot_path), str(portfolio_path), str(trade_path), args.config)
    print(f"Decision: {result['decision']['decision']}  regime={result['decision']['market_regime']}")
    out = args.out or "reports/demo_report.md"
    _write(result["markdown"], out)
    return 0


def cmd_version(args: argparse.Namespace) -> int:
    from . import __version__

    print(__version__)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ftea", description="Financial Trading Expert Agent engine")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate", help="validate a market snapshot")
    validate.add_argument("snapshot")
    validate.add_argument("--config")
    validate.set_defaults(func=cmd_validate)

    analyze = subparsers.add_parser("analyze", help="run the full analysis pipeline")
    analyze.add_argument("snapshot")
    analyze.add_argument("--portfolio")
    analyze.add_argument("--trade")
    analyze.add_argument("--config")
    analyze.add_argument("--out", help="write the Markdown report to this path")
    analyze.add_argument("--json", help="write the full JSON result to this path")
    analyze.add_argument("--verbose", action="store_true")
    analyze.set_defaults(func=cmd_analyze)

    demo = subparsers.add_parser("demo", help="run the bundled sample end-to-end")
    demo.add_argument("--config")
    demo.add_argument("--out")
    demo.set_defaults(func=cmd_demo)

    version = subparsers.add_parser("version", help="print the engine version")
    version.set_defaults(func=cmd_version)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())