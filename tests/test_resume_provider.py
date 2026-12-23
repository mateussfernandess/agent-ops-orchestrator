"""A retomada após aprovação usa o mesmo provedor gravado na execução."""

import pytest

from aop.orchestrator import Orchestrator
from aop.providers import MockProvider

from .conftest import WORKFLOW


class FakeAnthropic(MockProvider):
    """Respostas do mock, mas se apresenta como outro provedor."""

    name = "anthropic"


def test_approve_with_other_provider_is_refused_and_nothing_changes(store, ticket):
    run = Orchestrator(store, FakeAnthropic()).start(WORKFLOW, ticket)
    appr = run["context"]["pending_approval"]

    # Ex.: terminal sem ANTHROPIC_API_KEY, onde `auto` vira mock.
    with pytest.raises(ValueError, match="provedor 'anthropic'.*--provider anthropic"):
        Orchestrator(store, MockProvider()).decide(appr, True, by="revisora")

    assert store.get_approval(appr)["status"] == "pending"
    assert store.get_run(run["id"])["status"] == "waiting_approval"
    assert store.list_outbox() == []
    assert "approval_granted" not in [d["event"] for d in store.query_log(run_id=run["id"])]


def test_approve_with_recorded_provider_resumes(store, ticket):
    run = Orchestrator(store, FakeAnthropic()).start(WORKFLOW, ticket)
    appr = run["context"]["pending_approval"]
    run = Orchestrator(store, FakeAnthropic()).decide(appr, True, by="revisora")
    assert run["status"] == "completed"
    assert len(store.list_outbox()) == 1


def test_reject_does_not_need_the_same_provider(store, ticket):
    # Rejeitar não chama o LLM de novo, então qualquer provedor serve.
    run = Orchestrator(store, FakeAnthropic()).start(WORKFLOW, ticket)
    appr = run["context"]["pending_approval"]
    run = Orchestrator(store, MockProvider()).decide(appr, False, by="revisora", reason="não")
    assert run["status"] == "rejected"
    assert store.list_outbox() == []
