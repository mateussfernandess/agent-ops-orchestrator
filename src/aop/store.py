"""Persistência em SQLite: execuções, fila de aprovações, outbox e log de decisões.

O log de decisões é append-only: triggers do SQLite bloqueiam UPDATE e DELETE.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    workflow TEXT NOT NULL,
    workflow_path TEXT NOT NULL,
    provider TEXT NOT NULL,
    status TEXT NOT NULL,
    current_step INTEGER NOT NULL DEFAULT 0,
    context TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    step_id TEXT NOT NULL,
    agent TEXT NOT NULL,
    tool TEXT NOT NULL,
    tool_input TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    decided_by TEXT,
    decided_at TEXT,
    reason TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    sent_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    run_id TEXT NOT NULL,
    step_id TEXT,
    agent TEXT,
    event TEXT NOT NULL,
    input TEXT,
    output TEXT,
    tool TEXT,
    tool_input TEXT,
    approved_by TEXT,
    details TEXT
);
CREATE TRIGGER IF NOT EXISTS decisions_no_update BEFORE UPDATE ON decisions
BEGIN SELECT RAISE(ABORT, 'decisions é append-only'); END;
CREATE TRIGGER IF NOT EXISTS decisions_no_delete BEFORE DELETE ON decisions
BEGIN SELECT RAISE(ABORT, 'decisions é append-only'); END;
"""

DECISION_FIELDS = ("seq", "ts", "run_id", "step_id", "agent", "event", "input", "output",
                   "tool", "tool_input", "approved_by", "details")
_JSON_FIELDS = ("input", "output", "tool_input", "details")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dump(v: Any) -> str | None:
    if v is None:
        return None
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)


class Store:
    def __init__(self, path: str | Path = "aop.db"):
        self.path = str(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # ---- runs -------------------------------------------------------------
    def create_run(self, workflow: str, workflow_path: str, provider: str, context: dict) -> str:
        run_id = "run_" + uuid.uuid4().hex[:10]
        ts = now()
        self.conn.execute(
            "INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?)",
            (run_id, workflow, workflow_path, provider, "running", 0, json.dumps(context, ensure_ascii=False), ts, ts),
        )
        self.conn.commit()
        return run_id

    def update_run(self, run_id: str, *, status: str, current_step: int, context: dict) -> None:
        self.conn.execute(
            "UPDATE runs SET status=?, current_step=?, context=?, updated_at=? WHERE id=?",
            (status, current_step, json.dumps(context, ensure_ascii=False), now(), run_id),
        )
        self.conn.commit()

    def get_run(self, run_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["context"] = json.loads(d["context"])
        return d

    def list_runs(self, status: str | None = None) -> list[dict]:
        q, args = "SELECT id, workflow, provider, status, current_step, created_at, updated_at FROM runs", ()
        if status:
            q, args = q + " WHERE status=?", (status,)
        return [dict(r) for r in self.conn.execute(q + " ORDER BY rowid", args)]

    # ---- approvals --------------------------------------------------------
    def create_approval(self, run_id: str, step_id: str, agent: str, tool: str, tool_input: dict) -> str:
        appr_id = "apr_" + uuid.uuid4().hex[:10]
        self.conn.execute(
            "INSERT INTO approvals (id, run_id, step_id, agent, tool, tool_input, created_at) VALUES (?,?,?,?,?,?,?)",
            (appr_id, run_id, step_id, agent, tool, json.dumps(tool_input, ensure_ascii=False), now()),
        )
        self.conn.commit()
        return appr_id

    def get_approval(self, appr_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM approvals WHERE id=?", (appr_id,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["tool_input"] = json.loads(d["tool_input"])
        return d

    def list_approvals(self, status: str | None = "pending") -> list[dict]:
        q, args = "SELECT * FROM approvals", ()
        if status:
            q, args = q + " WHERE status=?", (status,)
        out = []
        for r in self.conn.execute(q + " ORDER BY rowid", args):
            d = dict(r)
            d["tool_input"] = json.loads(d["tool_input"])
            out.append(d)
        return out

    def decide_approval(self, appr_id: str, status: str, by: str, reason: str | None) -> None:
        cur = self.conn.execute(
            "UPDATE approvals SET status=?, decided_by=?, decided_at=?, reason=? WHERE id=? AND status='pending'",
            (status, by, now(), reason, appr_id),
        )
        self.conn.commit()
        if cur.rowcount != 1:
            raise ValueError(f"aprovação {appr_id} não está pendente")

    # ---- outbox -----------------------------------------------------------
    def add_outbox(self, run_id: str, recipient: str, subject: str, body: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO outbox (run_id, recipient, subject, body, sent_at) VALUES (?,?,?,?,?)",
            (run_id, recipient, subject, body, now()),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def list_outbox(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM outbox ORDER BY id")]

    # ---- decision log -----------------------------------------------------
    def log(self, run_id: str, event: str, *, step_id: str | None = None, agent: str | None = None,
            input: Any = None, output: Any = None, tool: str | None = None, tool_input: Any = None,
            approved_by: str | None = None, details: Any = None) -> int:
        cur = self.conn.execute(
            "INSERT INTO decisions (ts, run_id, step_id, agent, event, input, output, tool, tool_input, approved_by, details)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (now(), run_id, step_id, agent, event, _dump(input), _dump(output), tool, _dump(tool_input),
             approved_by, _dump(details)),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def query_log(self, *, run_id: str | None = None, agent: str | None = None, event: str | None = None,
                  tool: str | None = None) -> list[dict]:
        clauses, args = [], []
        for col, val in (("run_id", run_id), ("agent", agent), ("event", event), ("tool", tool)):
            if val:
                clauses.append(f"{col}=?")
                args.append(val)
        q = "SELECT * FROM decisions" + (" WHERE " + " AND ".join(clauses) if clauses else "") + " ORDER BY seq"
        rows = []
        for r in self.conn.execute(q, args):
            d = dict(r)
            for f in _JSON_FIELDS:
                if isinstance(d[f], str) and d[f][:1] in "{[":
                    try:
                        d[f] = json.loads(d[f])
                    except json.JSONDecodeError:
                        pass
            rows.append(d)
        return rows

    def export_jsonl(self, path: str | Path, rows: Iterable[dict] | None = None) -> int:
        rows = list(rows) if rows is not None else self.query_log()
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        return len(rows)
