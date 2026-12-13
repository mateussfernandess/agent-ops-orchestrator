from aop.cli import main
from aop.store import Store

from .conftest import WORKFLOW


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


def _err(capsys) -> str:
    err = capsys.readouterr().err
    assert "Traceback" not in err
    return err


def test_approvals_show_unknown_id_returns_1(tmp_path, capsys):
    db = str(tmp_path / "cli.db")
    assert main(["--db", db, "approvals", "show", "nao-existe"]) == 1
    captured = capsys.readouterr()
    assert "aprovação não encontrada: nao-existe" in captured.err
    assert "null" not in captured.out


def test_run_with_invalid_jsonl_line_returns_2_and_runs_nothing(tmp_path, capsys):
    db = str(tmp_path / "cli.db")
    entrada = tmp_path / "tickets.jsonl"
    entrada.write_text('{"id": "T-1", "subject": "ok", "body": "ok"}\n\n{"id": "T-2", sem aspas}\n',
                       encoding="utf-8")
    assert main(["--db", db, "--provider", "mock", "run", str(WORKFLOW), "--input", str(entrada)]) == 2
    assert "linha 3: JSON inválido" in _err(capsys)
    s = Store(db)
    assert s.list_runs() == []  # validação antes de executar: nada pela metade
    s.close()


def test_run_with_non_object_jsonl_line_returns_2(tmp_path, capsys):
    entrada = tmp_path / "tickets.jsonl"
    entrada.write_text('["lista", "não objeto"]\n', encoding="utf-8")
    db = str(tmp_path / "cli.db")
    assert main(["--db", db, "--provider", "mock", "run", str(WORKFLOW), "--input", str(entrada)]) == 2
    assert "linha 1: cada linha deve ser um objeto JSON" in _err(capsys)


def test_missing_input_or_workflow_file_returns_2(tmp_path, capsys):
    db = str(tmp_path / "cli.db")
    assert main(["--db", db, "--provider", "mock", "run", str(WORKFLOW),
                 "--input", str(tmp_path / "nao_existe.jsonl")]) == 2
    assert "nao_existe.jsonl" in _err(capsys)
    assert main(["--db", db, "--provider", "mock", "demo", "--n", "1",
                 "--workflow", str(tmp_path / "nao_existe.yaml")]) == 2
    assert "nao_existe.yaml" in _err(capsys)


def test_malformed_workflow_yaml_returns_2(tmp_path, capsys):
    wf = tmp_path / "quebrado.yaml"
    wf.write_text("name: x\nsteps: [sem fechar\n", encoding="utf-8")
    db = str(tmp_path / "cli.db")
    assert main(["--db", db, "--provider", "mock", "demo", "--n", "1", "--workflow", str(wf)]) == 2
    assert _err(capsys).startswith("erro:")
