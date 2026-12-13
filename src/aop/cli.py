"""CLI `aop`: executar workflows, gerenciar aprovações e consultar o log."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import yaml

from .orchestrator import Orchestrator
from .providers import get_provider
from .store import Store
from .synthetic import generate_tickets

DEFAULT_WORKFLOW = "workflows/ticket_triage.yaml"


def _store(args: argparse.Namespace) -> Store:
    if getattr(args, "_store", None) is None:
        args._store = Store(args.db or os.environ.get("AOP_DB", "aop.db"))
    return args._store


def _cell(v) -> str:
    return "" if v is None else str(v)


def _print_table(rows: list[dict], cols: list[str]) -> None:
    if not rows:
        print("(vazio)")
        return
    widths = {c: max(len(c), *(len(_cell(r.get(c))[:60]) for r in rows)) for c in cols}
    print("  ".join(c.ljust(widths[c]) for c in cols))
    for r in rows:
        print("  ".join(_cell(r.get(c))[:60].ljust(widths[c]) for c in cols))


def _summary(run: dict) -> str:
    extra = ""
    if run["status"] == "waiting_approval":
        extra = f" -> aprovação pendente {run['context'].get('pending_approval')}"
    return f"{run['id']}  status={run['status']}{extra}"


def _read_jsonl(path: str) -> list[dict]:
    """Lê o JSONL inteiro antes de iniciar qualquer execução: um erro na linha 5 não deixa
    as linhas 1-4 executadas pela metade."""
    payloads = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}, linha {n}: JSON inválido ({exc.msg})") from None
        if not isinstance(item, dict):
            raise ValueError(f"{path}, linha {n}: cada linha deve ser um objeto JSON")
        payloads.append(item)
    return payloads


def cmd_run(args: argparse.Namespace) -> int:
    store = _store(args)
    orch = Orchestrator(store, get_provider(args.provider))
    if args.input:
        payloads = _read_jsonl(args.input)
    else:
        payloads = generate_tickets(1)
    for p in payloads:
        print(_summary(orch.start(args.workflow, p)))
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    store = _store(args)
    orch = Orchestrator(store, get_provider(args.provider))
    print(f"Provedor: {orch.provider_for().name}")
    for t in generate_tickets(args.n):
        run = orch.start(args.workflow, t)
        print(f"{t['id']}  {t['subject'][:35]:<35}  {_summary(run)}")
    print("\nPróximo passo: aop approvals list  |  aop approvals approve <id> --by <nome>")
    return 0


def cmd_runs(args: argparse.Namespace) -> int:
    store = _store(args)
    if args.action == "list":
        _print_table(store.list_runs(args.status), ["id", "workflow", "provider", "status", "current_step", "updated_at"])
    else:
        run = store.get_run(args.run_id)
        if run is None:
            print(f"execução não encontrada: {args.run_id}", file=sys.stderr)
            return 1
        print(json.dumps(run, ensure_ascii=False, indent=2))
    return 0


def cmd_approvals(args: argparse.Namespace) -> int:
    store = _store(args)
    if args.action == "list":
        rows = store.list_approvals(None if args.all else "pending")
        for r in rows:
            r["preview"] = json.dumps(r["tool_input"], ensure_ascii=False)
        _print_table(rows, ["id", "run_id", "step_id", "agent", "tool", "status", "decided_by", "preview"])
        return 0
    if args.action == "show":
        appr = store.get_approval(args.approval_id)
        if appr is None:
            print(f"aprovação não encontrada: {args.approval_id}", file=sys.stderr)
            return 1
        print(json.dumps(appr, ensure_ascii=False, indent=2))
        return 0
    orch = Orchestrator(store, get_provider(args.provider))
    try:
        run = orch.decide(args.approval_id, args.action == "approve", args.by, args.reason)
    except ValueError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    print(_summary(run))
    return 0


def cmd_log(args: argparse.Namespace) -> int:
    store = _store(args)
    rows = store.query_log(run_id=args.run, agent=args.agent, event=args.event, tool=args.tool)
    if args.export:
        n = store.export_jsonl(args.export, rows)
        print(f"{n} decisões exportadas para {args.export}")
    else:
        _print_table(rows, ["seq", "ts", "run_id", "step_id", "agent", "event", "tool", "approved_by"])
    return 0


def cmd_outbox(args: argparse.Namespace) -> int:
    _print_table(_store(args).list_outbox(), ["id", "run_id", "recipient", "subject", "sent_at"])
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="aop", description="agent-ops-orchestrator")
    ap.add_argument("--db", help="caminho do SQLite (padrão: $AOP_DB ou aop.db)")
    ap.add_argument("--provider", help="mock | anthropic | auto (padrão: $AOP_PROVIDER ou auto)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("run", help="executa um workflow para cada ticket de um JSONL")
    p.add_argument("workflow", nargs="?", default=DEFAULT_WORKFLOW)
    p.add_argument("--input", help="arquivo JSONL com as entradas (padrão: 1 ticket sintético)")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("demo", help="gera tickets sintéticos e executa o workflow de exemplo")
    p.add_argument("--workflow", default=DEFAULT_WORKFLOW)
    p.add_argument("--n", type=int, default=7)
    p.set_defaults(fn=cmd_demo)

    p = sub.add_parser("runs", help="lista/mostra execuções")
    rs = p.add_subparsers(dest="action", required=True)
    q = rs.add_parser("list")
    q.add_argument("--status")
    q = rs.add_parser("show")
    q.add_argument("run_id")
    p.set_defaults(fn=cmd_runs)

    p = sub.add_parser("approvals", help="fila de aprovações humanas")
    s = p.add_subparsers(dest="action", required=True)
    q = s.add_parser("list")
    q.add_argument("--all", action="store_true", help="inclui decididas")
    q = s.add_parser("show")
    q.add_argument("approval_id")
    for action in ("approve", "reject"):
        q = s.add_parser(action)
        q.add_argument("approval_id")
        q.add_argument("--by", required=True, help="quem está decidindo")
        q.add_argument("--reason")
    p.set_defaults(fn=cmd_approvals)

    p = sub.add_parser("log", help="consulta/exporta o log de decisões")
    p.add_argument("--run")
    p.add_argument("--agent")
    p.add_argument("--event")
    p.add_argument("--tool")
    p.add_argument("--export", help="grava em JSONL")
    p.set_defaults(fn=cmd_log)

    p = sub.add_parser("outbox", help="e-mails 'enviados' (simulados)")
    p.set_defaults(fn=cmd_outbox)
    return ap


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        # arquivo inexistente, JSONL/YAML malformado, workflow inválido (WorkflowError é ValueError)
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    finally:
        if getattr(args, "_store", None) is not None:
            args._store.close()


if __name__ == "__main__":
    raise SystemExit(main())
