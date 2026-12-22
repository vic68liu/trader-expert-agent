"""Command-line interface for the FTEA engine."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .agents._helpers import closes, equity_entries
from .config import load_config
from .evaluation import run_evaluation
from .ledger import (
    RecommendationLedger,
    backfill,
    build_recommendations,
    evaluate_recommendations,
    performance_summary,
)
from .aqa import run_aqa
from .onboarding import run_etf
from .narrative import (
    NarrativeGuardrailError,
    build_prompt,
    command_narrator,
    http_narrator,
    narrate,
    narrator_from_env,
)
from .orchestration.pipeline import run_from_files
from .orchestration.scheduler import run_cycle, run_loop
from .providers import (
    FredConnector,
    ProviderError,
    TreasuryConnector,
    build_snapshot,
    get_price_provider,
    import_file,
    load_long_records,
    load_price_csv,
    write_snapshot,
)
from .providers.csv_json import metrics_from_records
from .providers.profile import fetch_etf_profile, update_master
from .reporting.full import build_full_report, write_full_report
from .store import (
    connect as db_connect,
    daily_summary as db_daily_summary,
    get_report as db_get_report,
    get_run as db_get_run,
    list_runs as db_list_runs,
    save_ledger as db_save_ledger,
    save_run as db_save_run,
)
from .validation import validate_snapshot
from .web import serve as serve_web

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
    snapshot = _read_json(args.snapshot)
    html = None
    if args.dashboard or args.full_html or args.db:
        html = build_full_report(result, snapshot)
    if args.dashboard:
        target = write_full_report(result, args.dashboard, snapshot)
        print(f"wrote {target}")
    if args.full_html:
        target = write_full_report(result, args.full_html, snapshot)
        print(f"wrote {target}")
    if args.db:
        connection = db_connect(args.db)
        try:
            run_id = db_save_run(connection, result, snapshot, html=html)
        finally:
            connection.close()
        print(f"saved run {run_id} to {args.db}")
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


def _prices_from_snapshot(snapshot: dict) -> dict[str, float]:
    prices: dict[str, float] = {}
    for entry in equity_entries(snapshot):
        ticker = entry.get("ticker")
        if not isinstance(ticker, str):
            continue
        price = entry.get("price")
        if isinstance(price, dict):
            price = price.get("value")
        if isinstance(price, (int, float)) and not isinstance(price, bool):
            prices[ticker] = float(price)
            continue
        series = closes(snapshot, ticker)
        if series:
            prices[ticker] = series[-1]
    return prices


def cmd_ledger_record(args: argparse.Namespace) -> int:
    snapshot = _read_json(args.snapshot)
    result = run_from_files(args.snapshot, args.portfolio, args.trade, args.config)
    recommendations = build_recommendations(result["decision"], snapshot, args.benchmark)
    ledger = RecommendationLedger(args.ledger)
    ids = ledger.record_many(recommendations)
    print(f"decision: {result['decision']['decision']}")
    for rec_id, recommendation in zip(ids, recommendations):
        print(f"recorded {rec_id} {recommendation['ticker']} {recommendation['direction']} actionable={recommendation['actionable']}")
    return 0


def cmd_ledger_evaluate(args: argparse.Namespace) -> int:
    if args.prices:
        prices = _read_json(args.prices)
    elif args.snapshot:
        prices = _prices_from_snapshot(_read_json(args.snapshot))
    else:
        print("provide --prices or --snapshot", file=sys.stderr)
        return 2
    prices = {str(key): float(value) for key, value in prices.items() if isinstance(value, (int, float))}
    ledger = RecommendationLedger(args.ledger)
    outcomes = evaluate_recommendations(ledger, prices, args.benchmark_price, args.timestamp)
    print(json.dumps(outcomes, indent=2))
    print(json.dumps(performance_summary(ledger), indent=2))
    return 0


def cmd_ledger_performance(args: argparse.Namespace) -> int:
    ledger = RecommendationLedger(args.ledger)
    print(json.dumps(performance_summary(ledger), indent=2))
    return 0


def cmd_ledger_list(args: argparse.Namespace) -> int:
    ledger = RecommendationLedger(args.ledger)
    for item in ledger.merged():
        outcome = item.get("outcome") or {}
        print(
            f"{item.get('rec_id')} {item.get('ticker')} {item.get('direction')} "
            f"entry={item.get('entry_reference_price')} status={item.get('status')} "
            f"return_pct={outcome.get('return_pct')}"
        )
    return 0


def _parse_price_pairs(pairs: list[str] | None) -> dict[str, list[dict]]:
    price_history: dict[str, list[dict]] = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise ProviderError(f"--price must be TICKER=PATH, got {pair!r}")
        ticker, path = pair.split("=", 1)
        price_history[ticker.strip()] = load_price_csv(path.strip())
    return price_history


def cmd_import(args: argparse.Namespace) -> int:
    document = import_file(args.input)
    if "data" in document and "metrics" not in document:
        snapshot = build_snapshot(base=document)
    else:
        records = document.get("metrics") if isinstance(document.get("metrics"), list) else load_long_records(args.input)
        entries = metrics_from_records(records, default_source=args.source)
        price_history = dict(document.get("price_history") or {})
        price_history.update(_parse_price_pairs(args.price))
        snapshot = build_snapshot(
            metrics=entries,
            price_history=price_history or None,
            timestamp=args.timestamp,
            dataset_id=args.dataset_id,
            market=args.market,
            metadata={"provider": args.source, "currency": "USD", "data_quality": "pending"},
        )
    target = write_snapshot(snapshot, args.out)
    print(f"wrote {target} ({len(snapshot['data'].get('macro', {}))} macro metrics, {len(snapshot['data'].get('price_history', {}))} price series)")
    return 0


def cmd_fetch_fred(args: argparse.Namespace) -> int:
    config = _read_json(args.config)
    specs = config.get("series") if isinstance(config, dict) else None
    if not isinstance(specs, list):
        print("FRED config must contain a 'series' list", file=sys.stderr)
        return 2
    connector = FredConnector(api_key=args.api_key)
    try:
        entries = connector.collect(specs)
    except ProviderError as exc:
        print(f"FRED error: {exc}", file=sys.stderr)
        return 1
    snapshot = build_snapshot(
        metrics=entries,
        timestamp=config.get("timestamp"),
        dataset_id=config.get("dataset_id"),
        market=config.get("market", "GLOBAL"),
        metadata={"provider": "FRED", "currency": "USD", "data_quality": "pending"},
    )
    target = write_snapshot(snapshot, args.out)
    print(f"wrote {target} ({len(entries)} FRED metrics)")
    return 0


def cmd_fetch_tga(args: argparse.Namespace) -> int:
    connector = TreasuryConnector()
    try:
        entries = connector.collect()
    except ProviderError as exc:
        print(f"Treasury error: {exc}", file=sys.stderr)
        return 1
    snapshot = build_snapshot(
        metrics=entries,
        timestamp=args.timestamp,
        dataset_id=args.dataset_id,
        metadata={"provider": "US Treasury Fiscal Data", "currency": "USD", "data_quality": "pending"},
    )
    target = write_snapshot(snapshot, args.out)
    print(f"wrote {target} (TGA)")
    return 0


def _load_result(args: argparse.Namespace) -> dict:
    if getattr(args, "result", None):
        return _read_json(args.result)
    return run_from_files(args.snapshot, args.portfolio, args.trade, args.config)


def cmd_dashboard(args: argparse.Namespace) -> int:
    result = _load_result(args)
    snapshot = _read_json(args.snapshot) if getattr(args, "snapshot", None) else None
    target = write_full_report(result, args.out, snapshot, title=args.title)
    print(f"wrote {target}")
    return 0


def cmd_narrate(args: argparse.Namespace) -> int:
    result = _load_result(args)
    if args.prompt_only:
        print(build_prompt(result))
        return 0
    narrator = None
    if args.narrator_cmd:
        narrator = command_narrator(args.narrator_cmd)
    elif args.llm_url:
        narrator = http_narrator(args.llm_url, args.llm_model or "gpt-4o-mini", args.llm_api_key)
    else:
        narrator = narrator_from_env()
    try:
        narrative = narrate(result, narrator)
    except NarrativeGuardrailError as exc:
        print(f"narrative guardrail rejected the output: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"narrator error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(narrative, indent=2))
    elif args.out:
        _write(narrative["narrative"], args.out)
    else:
        print(narrative["narrative"])
    return 0


def cmd_schedule(args: argparse.Namespace) -> int:
    def cycle() -> dict:
        snapshot = _read_json(args.snapshot)
        portfolio = _read_json(args.portfolio) if args.portfolio else None
        trade = _read_json(args.trade) if args.trade else None
        prices = _prices_from_snapshot(snapshot) if args.evaluate else None
        return run_cycle(
            snapshot,
            portfolio,
            trade,
            load_config(args.config),
            ledger_dir=args.ledger,
            report_dir=args.reports,
            evaluate_prices=prices,
            html_dir=args.html_dir,
            db_path=args.db,
        )

    def report(summary: dict) -> None:
        print(
            f"cycle decision={summary['decision']} regime={summary['market_regime']} "
            f"report={summary['report_path']} html={summary.get('html_path')} run={summary.get('run_id')} "
            f"recs={len(summary['recommendations'])} evaluated={len(summary['evaluated'])}"
        )

    iterations = None if args.iterations == 0 else args.iterations
    run_loop(cycle, interval_seconds=args.interval, iterations=iterations, on_cycle=report)
    return 0


def cmd_full_report(args: argparse.Namespace) -> int:
    result = _read_json(args.result)
    snapshot = _read_json(args.snapshot) if args.snapshot else None
    ledger = RecommendationLedger(args.ledger).merged() if args.ledger else None
    target = write_full_report(result, args.out, snapshot, ledger, args.title)
    print(f"wrote {target}")
    return 0


def cmd_db_init(args: argparse.Namespace) -> int:
    connection = db_connect(args.path)
    connection.close()
    print(f"initialized {args.path}")
    return 0


def cmd_db_save(args: argparse.Namespace) -> int:
    result = _read_json(args.result)
    snapshot = _read_json(args.snapshot) if args.snapshot else None
    ledger_records = RecommendationLedger(args.ledger).merged() if args.ledger else None
    html = build_full_report(result, snapshot, ledger_records, args.title) if snapshot else None
    connection = db_connect(args.path)
    try:
        run_id = db_save_run(connection, result, snapshot, args.run_id, html=html, title=args.title)
        ledger_counts = db_save_ledger(connection, args.ledger) if args.ledger else None
    finally:
        connection.close()
    if args.html_out and html:
        write_full_report(result, args.html_out, snapshot, ledger_records, args.title)
    print(f"saved run {run_id} (run_date={snapshot.get('timestamp', '')[:10] if snapshot else 'n/a'})")
    if ledger_counts:
        print(f"ledger: {ledger_counts}")
    return 0


def cmd_db_list(args: argparse.Namespace) -> int:
    connection = db_connect(args.path)
    try:
        runs = db_list_runs(connection, args.limit, args.date)
    finally:
        connection.close()
    print(json.dumps(runs, indent=2, default=str))
    return 0


def cmd_db_daily(args: argparse.Namespace) -> int:
    connection = db_connect(args.path)
    try:
        summary = db_daily_summary(connection, args.limit)
    finally:
        connection.close()
    print(json.dumps(summary, indent=2, default=str))
    return 0


def cmd_db_export(args: argparse.Namespace) -> int:
    connection = db_connect(args.path)
    try:
        report = db_get_report(connection, args.run_id)
    finally:
        connection.close()
    if report is None:
        print(f"no stored report for run: {args.run_id}", file=sys.stderr)
        return 1
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(report["html"], encoding="utf-8")
    print(f"wrote {target} ({len(report['html'])} bytes, run_date={report['run_date']})")
    return 0


def cmd_db_show(args: argparse.Namespace) -> int:
    connection = db_connect(args.path)
    try:
        record = db_get_run(connection, args.run_id)
    finally:
        connection.close()
    if record is None:
        print(f"run not found: {args.run_id}", file=sys.stderr)
        return 1
    print(json.dumps(record, indent=2, default=str))
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    summary = run_evaluation(args.scenario or None)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        for result in summary["results"]:
            status = "PASS" if result["passed"] else "FAIL"
            print(f"[{status}] {result['scenario']}: {result['detail']}")
        print(f"\n{summary['passed']}/{summary['total']} scenarios passed")
    return 0 if summary["failed"] == 0 else 1


def cmd_fetch_prices(args: argparse.Namespace) -> int:
    try:
        connector = get_price_provider(args.provider)
        price_history = {}
        for ticker in args.ticker:
            if args.provider == "yahoo":
                price_history[ticker] = connector.price_history(ticker, args.range, args.interval)
            elif args.provider in ("akshare", "eastmoney", "sina"):
                price_history[ticker] = connector.price_history(ticker, args.start, args.end)
            else:
                price_history[ticker] = connector.price_history(ticker)
    except ProviderError as exc:
        print(f"price provider error: {exc}", file=sys.stderr)
        return 1
    snapshot = build_snapshot(
        price_history=price_history,
        timestamp=args.timestamp,
        dataset_id=args.dataset_id,
        metadata={"provider": args.provider, "currency": "USD", "data_quality": "pending"},
    )
    target = write_snapshot(snapshot, args.out)
    print(f"wrote {target} ({len(price_history)} series)")
    return 0


def cmd_fetch_snapshot(args: argparse.Namespace) -> int:
    config = _read_json(args.fred_config) if args.fred_config else {}
    entries: list[dict] = []
    history: dict[str, dict[str, list[float]]] = {}
    try:
        if args.fred_config:
            fred = FredConnector(api_key=args.api_key)
            entries = fred.collect(config.get("series", []))
            for spec in config.get("history", []) or []:
                section = str(spec.get("section") or "liquidity")
                key = spec.get("key")
                series_id = spec.get("id")
                if not key or not series_id:
                    raise ProviderError("each FRED history item requires 'key' and 'id'")
                history.setdefault(section, {})[key] = fred.history(series_id, int(spec.get("limit", 60)))

        price_history: dict[str, list[dict]] = {}
        if args.price_provider and args.price_provider != "none":
            provider = get_price_provider(args.price_provider)
            for ticker in args.ticker or []:
                if args.price_provider == "yahoo":
                    price_history[ticker] = provider.price_history(ticker, args.range, args.interval)
                elif args.price_provider in ("akshare", "eastmoney", "sina"):
                    price_history[ticker] = provider.price_history(ticker, args.start, args.end)
                else:
                    price_history[ticker] = provider.price_history(ticker)
    except ProviderError as exc:
        print(f"fetch-snapshot error: {exc}", file=sys.stderr)
        return 1

    snapshot = build_snapshot(
        metrics=entries,
        history=history or None,
        price_history=price_history or None,
        timestamp=args.timestamp or config.get("timestamp"),
        dataset_id=args.dataset_id or config.get("dataset_id"),
        market=config.get("market", "GLOBAL"),
        metadata={
            "provider": "fetch-snapshot",
            "currency": config.get("currency", "USD"),
            "data_quality": "pending",
        },
    )
    target = write_snapshot(snapshot, args.out)
    print(
        f"wrote {target} ({len(entries)} metrics, {sum(len(v) for v in history.values())} history series, "
        f"{len(price_history)} price series)"
    )
    return 0


def cmd_ledger_backfill(args: argparse.Namespace) -> int:
    paths: list[Path] = []
    if args.snapshot_dir:
        paths.extend(sorted(Path(args.snapshot_dir).glob("*.json")))
    paths.extend(Path(path) for path in (args.snapshot or []))
    if not paths:
        print("provide --snapshot and/or --snapshot-dir", file=sys.stderr)
        return 2
    snapshots = [_read_json(str(path)) for path in paths]
    portfolio = _read_json(args.portfolio) if args.portfolio else None
    trade = _read_json(args.trade) if args.trade else None
    ledger = RecommendationLedger(args.ledger)
    summary = backfill(ledger, snapshots, portfolio, trade, load_config(args.config))
    summary["performance"] = performance_summary(ledger)
    print(json.dumps(summary, indent=2, default=str))
    return 0


def cmd_etf(args: argparse.Namespace) -> int:
    try:
        summary = run_etf(
            args.ticker,
            fred_config=args.fred_config,
            fred_snapshot=args.fred_snapshot,
            api_key=args.api_key,
            price_provider=args.price_provider,
            price_csv=args.price_csv,
            start=args.start,
            end=args.end,
            name=args.name,
            sector=args.sector,
            benchmark=args.benchmark,
            capital=args.capital,
            portfolio=_read_json(args.portfolio) if args.portfolio else None,
            with_trade=not args.no_trade,
            config=load_config(args.config),
            report_dir=args.reports,
            html_out=args.out,
            db_path=args.db,
            ledger_dir=args.ledger,
            timestamp=args.timestamp,
        )
    except ProviderError as exc:
        print(f"etf error: {exc}", file=sys.stderr)
        return 1
    print(f"ETF {summary['ticker']} ({summary['name']}): {summary['decision']} score={summary['score']:+.3f} signal={summary['signal']}")
    print(f"gates: data={summary['data_gate']} risk={summary['risk_gate']} audit={summary['audit_gate']}")
    if summary.get("trade"):
        print(f"plan: entry={summary['trade']['entry']} stop={summary['trade']['stop_loss']} risk={summary['trade']['risk_per_trade']}")
    print(f"html: {summary['html']}")
    print(f"report: {summary['markdown']}  json: {summary['json']}")
    if summary.get("run_id"):
        print(f"db run: {summary['run_id']}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    config = {
        "db": args.db,
        "reports": args.reports,
        "ledger": args.ledger,
        "fred_config": None if args.fred_snapshot else args.fred_config,
        "fred_snapshot": args.fred_snapshot,
        "price_provider": args.price_provider,
        "price_csv": args.price_csv,
        "capital": args.capital,
        "with_trade": not args.no_trade,
    }
    serve_web(config, args.host, args.port)
    return 0


def cmd_aqa(args: argparse.Namespace) -> int:
    result = _read_json(args.result)
    summary = run_aqa(result)
    print(json.dumps(summary, indent=2))
    return 0 if summary["status"] == "PASS" else 1


def cmd_fetch_profile(args: argparse.Namespace) -> int:
    profiles = []
    for ticker in args.ticker:
        try:
            profile = fetch_etf_profile(ticker)
        except ProviderError as exc:
            print(f"profile error for {ticker}: {exc}", file=sys.stderr)
            return 1
        profiles.append(profile)
        if args.update_master:
            path = update_master(ticker, profile, args.master)
            print(f"updated {path} with {ticker}")
    print(json.dumps(profiles, indent=2, ensure_ascii=False))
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
    analyze.add_argument("--dashboard", help="write the full HTML report to this path")
    analyze.add_argument("--full-html", help="write the full HTML report to this path")
    analyze.add_argument("--db", help="save the run and full HTML report to a SQLite database")
    analyze.add_argument("--verbose", action="store_true")
    analyze.set_defaults(func=cmd_analyze)

    demo = subparsers.add_parser("demo", help="run the bundled sample end-to-end")
    demo.add_argument("--config")
    demo.add_argument("--out")
    demo.set_defaults(func=cmd_demo)

    ledger = subparsers.add_parser("ledger", help="manage the recommendation ledger")
    ledger_sub = ledger.add_subparsers(dest="ledger_command", required=True)
    ledger_default = str(Path("data") / "ledger")

    record = ledger_sub.add_parser("record", help="run an analysis and record its recommendations")
    record.add_argument("snapshot")
    record.add_argument("--portfolio")
    record.add_argument("--trade")
    record.add_argument("--config")
    record.add_argument("--benchmark", default="SPY")
    record.add_argument("--ledger", default=ledger_default)
    record.set_defaults(func=cmd_ledger_record)

    evaluate = ledger_sub.add_parser("evaluate", help="mark open recommendations to market")
    evaluate.add_argument("--prices", help="JSON mapping {ticker: price}")
    evaluate.add_argument("--snapshot", help="snapshot whose prices close the open recommendations")
    evaluate.add_argument("--benchmark-price", type=float)
    evaluate.add_argument("--timestamp")
    evaluate.add_argument("--ledger", default=ledger_default)
    evaluate.set_defaults(func=cmd_ledger_evaluate)

    ledger_perf = ledger_sub.add_parser("performance", help="summarize recommendation performance")
    ledger_perf.add_argument("--ledger", default=ledger_default)
    ledger_perf.set_defaults(func=cmd_ledger_performance)

    ledger_list = ledger_sub.add_parser("list", help="list recommendation records")
    ledger_list.add_argument("--ledger", default=ledger_default)
    ledger_list.set_defaults(func=cmd_ledger_list)

    backfill_cmd = ledger_sub.add_parser("backfill", help="replay archived snapshots chronologically")
    backfill_cmd.add_argument("--snapshot", action="append", help="snapshot JSON (repeatable)")
    backfill_cmd.add_argument("--snapshot-dir", help="directory of snapshot JSON files")
    backfill_cmd.add_argument("--portfolio")
    backfill_cmd.add_argument("--trade")
    backfill_cmd.add_argument("--config")
    backfill_cmd.add_argument("--ledger", default=ledger_default)
    backfill_cmd.set_defaults(func=cmd_ledger_backfill)

    importer = subparsers.add_parser("import", help="import CSV/JSON metrics (and price CSVs) into a snapshot")
    importer.add_argument("input")
    importer.add_argument("--out", required=True)
    importer.add_argument("--price", action="append", help="attach TICKER=price.csv (repeatable)")
    importer.add_argument("--timestamp")
    importer.add_argument("--dataset-id")
    importer.add_argument("--market", default="GLOBAL")
    importer.add_argument("--source", default="csv")
    importer.set_defaults(func=cmd_import)

    fred = subparsers.add_parser("fetch-fred", help="fetch metrics from FRED into a snapshot")
    fred.add_argument("--config", required=True)
    fred.add_argument("--api-key", help="defaults to FRED_API_KEY")
    fred.add_argument("--out", required=True)
    fred.set_defaults(func=cmd_fetch_fred)

    fetch_prices = subparsers.add_parser("fetch-prices", help="fetch price history from a market provider")
    fetch_prices.add_argument("--provider", choices=["yahoo", "stooq", "akshare", "eastmoney", "sina"], default="yahoo")
    fetch_prices.add_argument("--ticker", action="append", required=True)
    fetch_prices.add_argument("--range", default="2y")
    fetch_prices.add_argument("--interval", default="1d")
    fetch_prices.add_argument("--start", help="AkShare start date (YYYYMMDD or YYYY-MM-DD)")
    fetch_prices.add_argument("--end", help="AkShare end date (YYYYMMDD or YYYY-MM-DD)")
    fetch_prices.add_argument("--timestamp")
    fetch_prices.add_argument("--dataset-id")
    fetch_prices.add_argument("--out", required=True)
    fetch_prices.set_defaults(func=cmd_fetch_prices)

    fetch_snapshot = subparsers.add_parser(
        "fetch-snapshot", help="build a snapshot from FRED metrics/history plus prices in one step"
    )
    fetch_snapshot.add_argument("--fred-config", help="FRED config with series + history")
    fetch_snapshot.add_argument("--api-key", help="defaults to FRED_API_KEY")
    fetch_snapshot.add_argument("--price-provider", choices=["eastmoney", "akshare", "sina", "yahoo", "stooq", "none"], default="akshare")
    fetch_snapshot.add_argument("--ticker", action="append", help="price ticker (repeatable)")
    fetch_snapshot.add_argument("--start")
    fetch_snapshot.add_argument("--end")
    fetch_snapshot.add_argument("--range", default="2y")
    fetch_snapshot.add_argument("--interval", default="1d")
    fetch_snapshot.add_argument("--timestamp")
    fetch_snapshot.add_argument("--dataset-id")
    fetch_snapshot.add_argument("--out", required=True)
    fetch_snapshot.set_defaults(func=cmd_fetch_snapshot)

    tga = subparsers.add_parser("fetch-tga", help="fetch the US Treasury General Account balance")
    tga.add_argument("--out", required=True)
    tga.add_argument("--timestamp")
    tga.add_argument("--dataset-id")
    tga.set_defaults(func=cmd_fetch_tga)

    dashboard = subparsers.add_parser("dashboard", help="render an HTML dashboard from a result or snapshot")
    dashboard.add_argument("--result", help="JSON result from 'analyze --json'")
    dashboard.add_argument("snapshot", nargs="?")
    dashboard.add_argument("--portfolio")
    dashboard.add_argument("--trade")
    dashboard.add_argument("--config")
    dashboard.add_argument("--out", default=str(Path("reports") / "dashboard.html"))
    dashboard.add_argument("--title", default="FTEA Market Dashboard")
    dashboard.set_defaults(func=cmd_dashboard)

    narrate_cmd = subparsers.add_parser("narrate", help="produce a guardrailed narrative of the decision")
    narrate_cmd.add_argument("--result", help="JSON result from 'analyze --json'")
    narrate_cmd.add_argument("snapshot", nargs="?")
    narrate_cmd.add_argument("--portfolio")
    narrate_cmd.add_argument("--trade")
    narrate_cmd.add_argument("--config")
    narrate_cmd.add_argument("--out")
    narrate_cmd.add_argument("--json", action="store_true")
    narrate_cmd.add_argument("--prompt-only", action="store_true", help="print the LLM prompt instead")
    narrate_cmd.add_argument("--narrator-cmd", help="external command that reads the prompt on stdin")
    narrate_cmd.add_argument("--llm-url", help="OpenAI-compatible chat-completions URL")
    narrate_cmd.add_argument("--llm-model", help="model name for --llm-url")
    narrate_cmd.add_argument("--llm-api-key", help="API key for --llm-url (or FTEA_LLM_API_KEY)")
    narrate_cmd.set_defaults(func=cmd_narrate)

    schedule = subparsers.add_parser("schedule", help="run analysis cycles on an interval")
    schedule.add_argument("snapshot")
    schedule.add_argument("--portfolio")
    schedule.add_argument("--trade")
    schedule.add_argument("--config")
    schedule.add_argument("--ledger", default=str(Path("data") / "ledger"))
    schedule.add_argument("--reports", default=str(Path("reports") / "scheduled"))
    schedule.add_argument("--html-dir", default=str(Path("reports") / "scheduled"))
    schedule.add_argument("--db", default=str(Path("data") / "ftea.db"))
    schedule.add_argument("--interval", type=float, default=3600.0)
    schedule.add_argument("--iterations", type=int, default=1, help="0 means run forever")
    schedule.add_argument("--evaluate", action="store_true", help="also mark open recommendations to market")
    schedule.set_defaults(func=cmd_schedule)

    full_report = subparsers.add_parser("full-report", help="write one HTML with every output of a run")
    full_report.add_argument("--result", required=True, help="JSON result from 'analyze --json'")
    full_report.add_argument("--snapshot", help="snapshot JSON to include provenance")
    full_report.add_argument("--ledger", help="ledger directory to include records")
    full_report.add_argument("--out", required=True)
    full_report.add_argument("--title", default="FTEA Full Report")
    full_report.set_defaults(func=cmd_full_report)

    db = subparsers.add_parser("db", help="persist runs, reports and ledger to SQLite")
    db_sub = db.add_subparsers(dest="db_command", required=True)
    db_default = str(Path("data") / "ftea.db")

    db_init = db_sub.add_parser("init", help="create the database schema")
    db_init.add_argument("--path", default=db_default)
    db_init.set_defaults(func=cmd_db_init)

    db_save = db_sub.add_parser("save", help="save a run/result and optional snapshot/ledger")
    db_save.add_argument("--result", required=True)
    db_save.add_argument("--snapshot")
    db_save.add_argument("--ledger")
    db_save.add_argument("--run-id")
    db_save.add_argument("--html-out", help="also write the generated full HTML to this path")
    db_save.add_argument("--title", default="FTEA Full Report")
    db_save.add_argument("--path", default=db_default)
    db_save.set_defaults(func=cmd_db_save)

    db_list = db_sub.add_parser("list", help="list saved runs (optionally by date)")
    db_list.add_argument("--limit", type=int, default=50)
    db_list.add_argument("--date", help="filter by run_date YYYY-MM-DD")
    db_list.add_argument("--path", default=db_default)
    db_list.set_defaults(func=cmd_db_list)

    db_show = db_sub.add_parser("show", help="show one saved run")
    db_show.add_argument("run_id")
    db_show.add_argument("--path", default=db_default)
    db_show.set_defaults(func=cmd_db_show)

    db_daily = db_sub.add_parser("daily", help="summarize runs by date")
    db_daily.add_argument("--limit", type=int, default=60)
    db_daily.add_argument("--path", default=db_default)
    db_daily.set_defaults(func=cmd_db_daily)

    db_export = db_sub.add_parser("export", help="write a stored HTML report to a file")
    db_export.add_argument("run_id")
    db_export.add_argument("--out", required=True)
    db_export.add_argument("--path", default=db_default)
    db_export.set_defaults(func=cmd_db_export)

    evaluate = subparsers.add_parser("evaluate", help="run the agent evaluation acceptance scenarios")
    evaluate.add_argument("--scenario", action="append", help="run only these scenarios (repeatable)")
    evaluate.add_argument("--json", action="store_true")
    evaluate.set_defaults(func=cmd_evaluate)

    etf = subparsers.add_parser("etf", help="onboard an ETF end to end (data, agents, full HTML, DB, ledger)")
    etf.add_argument("ticker")
    etf.add_argument("--name")
    etf.add_argument("--sector")
    etf.add_argument("--benchmark", help="benchmark ticker for relative strength")
    etf.add_argument("--fred-config", default=str(Path("config") / "fred.example.json"))
    etf.add_argument("--fred-snapshot", help="reuse a pre-fetched FRED snapshot instead of the API")
    etf.add_argument("--api-key", help="defaults to FRED_API_KEY")
    etf.add_argument("--price-provider", choices=["eastmoney", "akshare", "sina", "yahoo", "stooq"], default="eastmoney")
    etf.add_argument("--price-csv", help="use a local OHLCV CSV instead of the provider")
    etf.add_argument("--start")
    etf.add_argument("--end")
    etf.add_argument("--capital", type=float, default=1_000_000.0)
    etf.add_argument("--portfolio", help="confirmed portfolio JSON (otherwise assumed default)")
    etf.add_argument("--no-trade", action="store_true", help="skip the default sizing plan")
    etf.add_argument("--config")
    etf.add_argument("--reports", default=str(Path("reports") / "etf"))
    etf.add_argument("--out", help="HTML output path")
    etf.add_argument("--db", default=str(Path("data") / "ftea.db"))
    etf.add_argument("--ledger", default=str(Path("data") / "ledger"))
    etf.add_argument("--timestamp")
    etf.set_defaults(func=cmd_etf)

    serve = subparsers.add_parser("serve", help="local web UI/API to input an ETF number")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--db", default=str(Path("data") / "ftea.db"))
    serve.add_argument("--reports", default=str(Path("reports") / "web"))
    serve.add_argument("--ledger", default=str(Path("data") / "ledger"))
    serve.add_argument("--fred-config", default=str(Path("config") / "fred.example.json"))
    serve.add_argument("--fred-snapshot", help="reuse a pre-fetched FRED snapshot (no API key)")
    serve.add_argument("--price-provider", choices=["sina", "eastmoney", "akshare", "yahoo", "stooq"], default="sina")
    serve.add_argument("--price-csv", help="fixed local price CSV (advanced)")
    serve.add_argument("--capital", type=float, default=1_000_000.0)
    serve.add_argument("--no-trade", action="store_true")
    serve.set_defaults(func=cmd_serve)

    profile = subparsers.add_parser("fetch-profile", help="fetch ETF identity/AUM/fee/index from Eastmoney")
    profile.add_argument("--ticker", action="append", required=True)
    profile.add_argument("--update-master", action="store_true")
    profile.add_argument("--master", help="instrument master path (default config/instruments.json)")
    profile.set_defaults(func=cmd_fetch_profile)

    aqa = subparsers.add_parser("aqa", help="run deterministic Agent Quality Assurance on a result")
    aqa.add_argument("--result", required=True)
    aqa.set_defaults(func=cmd_aqa)

    version = subparsers.add_parser("version", help="print the engine version")
    version.set_defaults(func=cmd_version)

    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())