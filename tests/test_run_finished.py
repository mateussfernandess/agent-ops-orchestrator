"""Toda execução que chega a um estado terminal fecha o log com um único run_finished."""

from aop.orchestrator import TERMINAL, Orchestrator
from aop.providers import MockProvider

from .conftest import WORKFLOW


class Boom(MockProvider):
    def complete(self, *a, **k):
        raise RuntimeError("timeout")


def test_every_terminal_run_has_one_run_finished(store, ticket):
    orch = Orchestrator(store, MockProvider())
    approved = orch.start(WORKFLOW, ticket)
    orch.decide(approved["context"]["pending_approval"], True, by="revisora")
    rejected = orch.start(WORKFLOW, ticket)
    orch.decide(rejected["context"]["pending_approval"], False, by="revisora")
    Orchestrator(store, Boom()).start(WORKFLOW, ticket)
    orch.start(WORKFLOW, ticket)  # fica em waiting_approval

    runs = store.list_runs()
    assert {r["status"] for r in runs} == TERMINAL | {"waiting_approval"}
    for run in runs:
        outs = [d["output"] for d in store.query_log(run_id=run["id"], event="run_finished")]
        expected = [run["status"]] if run["status"] in TERMINAL else []
        assert outs == expected, run
