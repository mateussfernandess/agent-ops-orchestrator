from pathlib import Path

import pytest

from aop.store import Store

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "workflows" / "ticket_triage.yaml"


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "test.db")
    yield s
    s.close()


@pytest.fixture
def ticket():
    return {"id": "TCK-1", "customer": "Ana Teste", "email": "ana@exemplo.test",
            "subject": "Dúvida sobre fatura", "body": "Cobrança duplicada na fatura."}


@pytest.fixture(autouse=True)
def no_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("AOP_PROVIDER", raising=False)
