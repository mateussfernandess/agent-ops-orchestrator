import pytest

from aop.workflow import WorkflowError, load_workflow, parse_workflow, render

from .conftest import WORKFLOW


def test_load_example_workflow():
    wf = load_workflow(WORKFLOW)
    assert [s.id for s in wf.steps] == ["triage", "research", "draft", "dispatch"]
    assert wf.approval_required == {"send_email"}
    assert wf.agents["redator"].allowed_tools == []


def test_unknown_tool_is_rejected():
    with pytest.raises(WorkflowError):
        parse_workflow({"name": "x", "agents": {"a": {"allowed_tools": ["rm_rf"]}},
                        "steps": [{"id": "s", "agent": "a"}]})


def test_unknown_agent_is_rejected():
    with pytest.raises(WorkflowError):
        parse_workflow({"name": "x", "agents": {}, "steps": [{"id": "s", "agent": "ghost"}]})


@pytest.mark.parametrize("data, trecho", [
    ({"name": "x", "agents": {"a": {}}, "steps": [{"agent": "a"}]}, "id"),
    ({"name": "x", "agents": {"a": {}}, "steps": [{"id": "s"}]}, "agent"),
    ({"name": "x", "agents": {"a": {}}, "steps": ["s"]}, "mapeamento"),
    ({"name": "x", "agents": {"a": {}}, "steps": []}, "não vazia"),
    ({"name": "x", "agents": ["a"], "steps": [{"id": "s", "agent": "a"}]}, "agents"),
    ({"name": "x", "agents": {"a": "texto"}, "steps": [{"id": "s", "agent": "a"}]}, "agente 'a'"),
])
def test_malformed_yaml_raises_workflow_error(data, trecho):
    with pytest.raises(WorkflowError) as exc:
        parse_workflow(data)
    assert trecho in str(exc.value)


@pytest.mark.parametrize("data, trecho", [
    # texto solto em vez de lista: antes virava ['s', 'e', 'n', ...] e o erro citava "s"
    ({"name": "x", "agents": {"a": {}}, "steps": [{"id": "s", "agent": "a"}],
      "approval_required": "send_email"}, "approval_required deve ser uma lista"),
    ({"name": "x", "agents": {"a": {"allowed_tools": "search_kb"}}, "steps": [{"id": "s", "agent": "a"}]},
     "agente 'a': allowed_tools deve ser uma lista"),
    # mapeamento/itens não textuais também são recusados
    ({"name": "x", "agents": {"a": {}}, "steps": [{"id": "s", "agent": "a"}],
      "approval_required": {"send_email": True}}, "approval_required deve ser uma lista"),
    ({"name": "x", "agents": {"a": {}}, "steps": [{"id": "s", "agent": "a"}],
      "approval_required": [{"send_email": None}]}, "approval_required deve ser uma lista"),
])
def test_tool_fields_must_be_lists(data, trecho):
    with pytest.raises(WorkflowError) as exc:
        parse_workflow(data)
    assert trecho in str(exc.value)


def test_empty_approval_required_is_empty_set():
    # "approval_required:" sem itens no YAML chega como None; antes dava TypeError
    wf = parse_workflow({"name": "x", "agents": {"a": {"allowed_tools": None}},
                         "steps": [{"id": "s", "agent": "a"}], "approval_required": None})
    assert wf.approval_required == set() and wf.agents["a"].allowed_tools == []


def test_agent_without_body_is_accepted():
    wf = parse_workflow({"name": "x", "agents": {"a": None}, "steps": [{"id": "s", "agent": "a"}]})
    assert wf.agents["a"].allowed_tools == [] and wf.agents["a"].role == "a"


def test_render_templates():
    ctx = {"input": {"id": "T1"}, "steps": {"a": {"tool_results": [{"x": 1}]}}}
    assert render("id={{ input.id }} r={{steps.a.tool_results}} m={{ nada.aqui }}", ctx) == 'id=T1 r=[{"x": 1}] m='
