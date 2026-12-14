import subprocess
import sys

from aop.cli import main
from aop.store import Store

from .conftest import WORKFLOW


def test_python_m_aop_runs_the_cli(tmp_path):
    db = str(tmp_path / "m.db")
    r = subprocess.run([sys.executable, "-m", "aop", "--db", db, "--provider", "mock", "demo", "--n", "1",
                        "--workflow", str(WORKFLOW)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    assert "Provedor:" in r.stdout
    r = subprocess.run([sys.executable, "-m", "aop", "--help"], capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 0 and "usage: aop" in r.stdout


def test_demo_and_approval_flow(tmp_path, capsys):
    db = str(tmp_path / "cli.db")
    assert main(["--db", db, "--provider", "mock", "demo", "--n", "3", "--workflow", str(WORKFLOW)]) == 0
    s = Store(db)
    pending = s.list_approvals()
    assert len(pending) == 3
    assert main(["--db", db, "approvals", "approve", pending[0]["id"], "--by", "revisor"]) == 0
    assert main(["--db", db, "approvals", "reject", pending[1]["id"], "--by", "revisor", "--reason", "não"]) == 0
    assert main(["--db", db, "approvals", "approve", pending[1]["id"], "--by", "revisor"]) == 1
    out = tmp_path / "log.jsonl"
    assert main(["--db", db, "log", "--export", str(out)]) == 0
    assert out.read_text(encoding="utf-8").count("\n") == len(s.query_log())
    assert {r["status"] for r in s.list_runs()} == {"completed", "rejected", "waiting_approval"}
    s.close()
