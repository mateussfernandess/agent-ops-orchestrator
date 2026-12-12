import json
import sqlite3

import pytest


def test_decision_log_is_append_only(store):
    store.log("run_x", "run_started", input={"a": 1})
    with pytest.raises(sqlite3.DatabaseError):
        store.conn.execute("UPDATE decisions SET event='forjado'")
    with pytest.raises(sqlite3.DatabaseError):
        store.conn.execute("DELETE FROM decisions")
    assert store.query_log()[0]["event"] == "run_started"


def test_query_filters_and_export(store, tmp_path):
    store.log("r1", "agent_output", agent="a1", output="texto")
    store.log("r1", "tool_called", agent="a2", tool="search_kb", tool_input={"topic": "bug"})
    store.log("r2", "tool_called", agent="a2", tool="search_kb")
    assert len(store.query_log(run_id="r1")) == 2
    assert len(store.query_log(agent="a2", tool="search_kb")) == 2
    out = tmp_path / "exp" / "log.jsonl"
    assert store.export_jsonl(out, store.query_log(run_id="r1")) == 2
    lines = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    assert lines[1]["tool_input"] == {"topic": "bug"}
    assert set(lines[0]) >= {"seq", "ts", "run_id", "agent", "event", "input", "output", "tool", "approved_by"}
