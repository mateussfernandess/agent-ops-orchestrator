from types import SimpleNamespace

import pytest

from aop.providers import MockProvider, get_provider
from aop.providers.anthropic_provider import AnthropicProvider
from aop.tools import REGISTRY
from aop.workflow import Agent


def test_auto_uses_mock_without_key():
    assert isinstance(get_provider("auto"), MockProvider)


def test_anthropic_requires_key():
    with pytest.raises(RuntimeError):
        get_provider("anthropic")


class FakeMessages:
    def __init__(self, response):
        self.response, self.calls = response, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def fake_client(response):
    msgs = FakeMessages(response)
    return SimpleNamespace(beta=SimpleNamespace(messages=msgs)), msgs


def test_anthropic_provider_maps_tool_use(monkeypatch):
    monkeypatch.delenv("AOP_MODEL", raising=False)
    resp = SimpleNamespace(model="claude-sonnet-5-5", stop_reason="tool_use", content=[
        SimpleNamespace(type="text", text='{"category": "bug", "priority": "media"}'),
        SimpleNamespace(type="tool_use", name="set_priority", input={"ticket_id": "T1", "priority": "media"}),
    ])
    client, msgs = fake_client(resp)
    agent = Agent("triador", "triage", "sys", ["set_priority"])
    out = AnthropicProvider(client=client).complete(agent, "ticket", [REGISTRY["set_priority"]], {})
    assert out.tool_calls[0].name == "set_priority" and out.tool_calls[0].input["priority"] == "media"
    sent = msgs.calls[0]
    assert sent["model"] == "claude-sonnet-5-5"
    assert [t["name"] for t in sent["tools"]] == ["set_priority"]
    assert sent["system"] == "sys"


def test_anthropic_provider_model_from_env(monkeypatch):
    monkeypatch.setenv("AOP_MODEL", "claude-opus-5-5")
    client, msgs = fake_client(SimpleNamespace(stop_reason="end_turn", content=[]))
    AnthropicProvider(client=client).complete(Agent("a", "r", "", []), "oi", [], {})
    assert msgs.calls[0]["model"] == "claude-opus-5-5" and "tools" not in msgs.calls[0]


def test_anthropic_provider_handles_refusal():
    client, _ = fake_client(SimpleNamespace(stop_reason="refusal", content=[]))
    out = AnthropicProvider(client=client).complete(Agent("a", "r", "", []), "x", [], {})
    assert out.tool_calls == [] and out.meta["stop_reason"] == "refusal"
