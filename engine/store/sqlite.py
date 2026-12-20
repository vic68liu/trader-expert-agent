"""SQLite persistence for FTEA runs, agent reports and ledger records.

SQLite is used so persistence works with zero external services. The schema keeps
queryable summary columns plus the full JSON payload for auditability.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
  dataset_id TEXT PRIMARY KEY,
  as_of TEXT,
  market TEXT,
  provider TEXT,
  saved_at TEXT NOT NULL,
  payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  dataset_id TEXT,
  as_of TEXT,
  run_date TEXT,
  decision TEXT,
  market_regime TEXT,
  score REAL,
  confidence REAL,
  data_gate TEXT,
  risk_gate TEXT,
  audit_gate TEXT,
  created_at TEXT NOT NULL,
  snapshot_id TEXT,
  result_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_reports (
  run_id TEXT NOT NULL,
  agent TEXT NOT NULL,
  status TEXT,
  confidence REAL,
  payload TEXT NOT NULL,
  PRIMARY KEY (run_id, agent)
);
CREATE TABLE IF NOT EXISTS opportunities (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  asset TEXT,
  ticker TEXT,
  direction TEXT,
  horizon TEXT,
  payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conflicts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  agents TEXT,
  conflict TEXT,
  resolution TEXT
);
CREATE TABLE IF NOT EXISTS ledger_recommendations (
  rec_id TEXT PRIMARY KEY,
  timestamp TEXT,
  ticker TEXT,
  direction TEXT,
  entry REAL,
  status TEXT,
  actionable INTEGER,
  payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger_outcomes (
  rec_id TEXT PRIMARY KEY,
  evaluated_at TEXT,
  return_pct REAL,
  benchmark_return_pct REAL,
  alpha_pct REAL,
  payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
  run_id TEXT PRIMARY KEY,
  run_date TEXT NOT NULL,
  title TEXT,
  html TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runs_created ON runs(created_at);
CREATE INDEX IF NOT EXISTS idx_runs_date ON runs(run_date);
CREATE INDEX IF NOT EXISTS idx_agents_run ON agent_reports(run_id);
CREATE INDEX IF NOT EXISTS idx_reports_date ON reports(run_date);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def connect(path: str | Path = "data/ftea.db") -> sqlite3.Connection:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(target)
    connection.row_factory = sqlite3.Row
    init_db(connection)
    return connection


def init_db(connection: sqlite3.Connection) -> None:
    connection.executescript(SCHEMA)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(runs)")}
    if "run_date" not in columns:
        connection.execute("ALTER TABLE runs ADD COLUMN run_date TEXT")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_runs_date ON runs(run_date)")
    connection.commit()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _run_date(result: Mapping[str, Any], snapshot: Mapping[str, Any] | None) -> str:
    decision = result.get("decision") or {}
    for value in (decision.get("as_of"), (snapshot or {}).get("timestamp")):
        if isinstance(value, str) and len(value) >= 10:
            return value[:10]
    return datetime.now(timezone.utc).date().isoformat()


def save_report(
    connection: sqlite3.Connection,
    run_id: str,
    run_date: str,
    html: str,
    title: str | None = None,
) -> None:
    connection.execute(
        """
        INSERT INTO reports (run_id, run_date, title, html, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(run_id) DO UPDATE SET
          run_date=excluded.run_date, title=excluded.title, html=excluded.html
        """,
        (run_id, run_date, title, html, _now()),
    )
    connection.commit()


def save_snapshot(connection: sqlite3.Connection, snapshot: Mapping[str, Any]) -> str:
    dataset_id = str(snapshot.get("dataset_id") or "unknown")
    metadata = snapshot.get("metadata") if isinstance(snapshot.get("metadata"), Mapping) else {}
    connection.execute(
        """
        INSERT INTO snapshots (dataset_id, as_of, market, provider, saved_at, payload)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(dataset_id) DO UPDATE SET
          as_of=excluded.as_of, market=excluded.market, provider=excluded.provider,
          saved_at=excluded.saved_at, payload=excluded.payload
        """,
        (
            dataset_id,
            snapshot.get("timestamp"),
            snapshot.get("market"),
            metadata.get("provider"),
            _now(),
            _json(snapshot),
        ),
    )
    connection.commit()
    return dataset_id


def _run_id(result: Mapping[str, Any], created_at: str) -> str:
    decision = result.get("decision") or {}
    digest = hashlib.sha1(
        _json(
            {
                "created_at": created_at,
                "dataset_id": (result.get("validation") or {}).get("dataset_id"),
                "decision": decision.get("decision"),
                "score": decision.get("score"),
            }
        ).encode("utf-8")
    ).hexdigest()[:10]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"RUN-{stamp}-{digest}"


def save_run(
    connection: sqlite3.Connection,
    result: Mapping[str, Any],
    snapshot: Mapping[str, Any] | None = None,
    run_id: str | None = None,
    html: str | None = None,
    title: str | None = None,
) -> str:
    decision = result.get("decision") or {}
    created_at = _now()
    run_id = run_id or _run_id(result, created_at)
    run_date = _run_date(result, snapshot)
    snapshot_id = None
    if snapshot is not None:
        snapshot_id = save_snapshot(connection, snapshot)

    connection.execute(
        """
        INSERT INTO runs (run_id, dataset_id, as_of, run_date, decision, market_regime, score, confidence,
                          data_gate, risk_gate, audit_gate, created_at, snapshot_id, result_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(run_id) DO UPDATE SET result_json=excluded.result_json, run_date=excluded.run_date
        """,
        (
            run_id,
            snapshot_id or (snapshot or {}).get("dataset_id"),
            decision.get("as_of"),
            run_date,
            decision.get("decision"),
            decision.get("market_regime"),
            decision.get("score"),
            decision.get("confidence"),
            decision.get("data_gate"),
            decision.get("risk_gate"),
            decision.get("audit_gate"),
            created_at,
            snapshot_id,
            _json(result),
        ),
    )

    connection.execute("DELETE FROM agent_reports WHERE run_id=?", (run_id,))
    for agent, report in (result.get("reports") or {}).items():
        connection.execute(
            "INSERT INTO agent_reports (run_id, agent, status, confidence, payload) VALUES (?, ?, ?, ?, ?)",
            (run_id, agent, report.get("status"), report.get("confidence"), _json(report)),
        )

    connection.execute("DELETE FROM opportunities WHERE run_id=?", (run_id,))
    for item in decision.get("opportunities", []) or []:
        connection.execute(
            "INSERT INTO opportunities (run_id, asset, ticker, direction, horizon, payload) VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, item.get("asset"), item.get("ticker"), item.get("direction"), item.get("horizon"), _json(item)),
        )

    connection.execute("DELETE FROM conflicts WHERE run_id=?", (run_id,))
    for item in decision.get("conflicts", []) or []:
        connection.execute(
            "INSERT INTO conflicts (run_id, agents, conflict, resolution) VALUES (?, ?, ?, ?)",
            (run_id, ", ".join(item.get("agents", [])), item.get("conflict"), item.get("resolution")),
        )

    connection.commit()
    if html is not None:
        save_report(connection, run_id, run_date, html, title)
    return run_id


def save_ledger(connection: sqlite3.Connection, directory: str | Path = "data/ledger") -> dict[str, int]:
    base = Path(directory)
    recommendations = base / "recommendations.jsonl"
    outcomes = base / "outcomes.jsonl"
    rec_count = 0
    outcome_count = 0
    for path, table in ((recommendations, "ledger_recommendations"), (outcomes, "ledger_outcomes")):
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if table == "ledger_recommendations":
                connection.execute(
                    """
                    INSERT INTO ledger_recommendations
                      (rec_id, timestamp, ticker, direction, entry, status, actionable, payload)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(rec_id) DO UPDATE SET status=excluded.status, payload=excluded.payload
                    """,
                    (
                        record.get("rec_id"),
                        record.get("timestamp"),
                        record.get("ticker"),
                        record.get("direction"),
                        record.get("entry_reference_price"),
                        record.get("status"),
                        1 if record.get("actionable") else 0,
                        _json(record),
                    ),
                )
                rec_count += 1
            else:
                connection.execute(
                    """
                    INSERT INTO ledger_outcomes
                      (rec_id, evaluated_at, return_pct, benchmark_return_pct, alpha_pct, payload)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(rec_id) DO UPDATE SET payload=excluded.payload
                    """,
                    (
                        record.get("rec_id"),
                        record.get("evaluated_at"),
                        record.get("return_pct"),
                        record.get("benchmark_return_pct"),
                        record.get("alpha_pct"),
                        _json(record),
                    ),
                )
                outcome_count += 1
    connection.commit()
    return {"recommendations": rec_count, "outcomes": outcome_count}


def list_runs(connection: sqlite3.Connection, limit: int = 50, date: str | None = None) -> list[dict[str, Any]]:
    query = (
        "SELECT run_id, dataset_id, as_of, run_date, decision, market_regime, score, confidence, "
        "data_gate, risk_gate, audit_gate, created_at, "
        "(SELECT COUNT(*) FROM reports WHERE reports.run_id = runs.run_id) AS has_report "
        "FROM runs"
    )
    params: list[Any] = []
    if date:
        query += " WHERE run_date = ?"
        params.append(date)
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    rows = connection.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def get_run(connection: sqlite3.Connection, run_id: str) -> dict[str, Any] | None:
    row = connection.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if row is None:
        return None
    record = dict(row)
    record["result"] = json.loads(record.pop("result_json"))
    reports = connection.execute("SELECT agent, status, confidence, payload FROM agent_reports WHERE run_id=?", (run_id,)).fetchall()
    record["reports"] = {item["agent"]: json.loads(item["payload"]) for item in reports}
    record["has_report"] = connection.execute("SELECT 1 FROM reports WHERE run_id=?", (run_id,)).fetchone() is not None
    return record


def get_report(connection: sqlite3.Connection, run_id: str) -> dict[str, Any] | None:
    row = connection.execute("SELECT run_id, run_date, title, html, created_at FROM reports WHERE run_id=?", (run_id,)).fetchone()
    return dict(row) if row else None


def daily_summary(connection: sqlite3.Connection, limit: int = 60) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT run_date, COUNT(*) AS runs,
               GROUP_CONCAT(DISTINCT decision) AS decisions,
               SUM(CASE WHEN risk_gate = 'OPEN' THEN 1 ELSE 0 END) AS risk_open,
               SUM(CASE WHEN audit_gate = 'PASS' THEN 1 ELSE 0 END) AS audit_pass
        FROM runs
        WHERE run_date IS NOT NULL
        GROUP BY run_date
        ORDER BY run_date DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]