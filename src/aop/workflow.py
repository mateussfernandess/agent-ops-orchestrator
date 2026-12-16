"""Carregamento e validação de workflows definidos em YAML."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class WorkflowError(ValueError):
    pass


@dataclass
class Agent:
    name: str
    role: str
    system_prompt: str
    allowed_tools: list[str] = field(default_factory=list)


@dataclass
class Step:
    id: str
    agent: str
    prompt: str


@dataclass
class Workflow:
    name: str
    description: str
    agents: dict[str, Agent]
    steps: list[Step]
    approval_required: set[str]

    def step_index(self, step_id: str) -> int:
        for i, s in enumerate(self.steps):
            if s.id == step_id:
                return i
        raise WorkflowError(f"passo inexistente: {step_id}")


def load_workflow(path: str | Path) -> Workflow:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return parse_workflow(data)


def _tool_list(value: Any, where: str) -> list[str]:
    """Lê uma lista de nomes de ferramentas do YAML.

    Campo vazio (`None`) vale como lista vazia. Texto solto (`send_email` em vez
    de `[send_email]`) é recusado com mensagem clara: antes virava uma lista de
    letras e o erro dizia "ferramenta desconhecida: s".
    """
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(t, str) for t in value):
        raise WorkflowError(f"{where} deve ser uma lista de nomes de ferramentas, ex.: [send_email]")
    return list(value)


def parse_workflow(data: dict[str, Any]) -> Workflow:
    from .tools import REGISTRY

    if not isinstance(data, dict):
        raise WorkflowError("workflow deve ser um mapeamento YAML")
    for key in ("name", "agents", "steps"):
        if key not in data:
            raise WorkflowError(f"campo obrigatório ausente: {key}")

    if not isinstance(data["agents"], dict):
        raise WorkflowError("'agents' deve ser um mapeamento nome -> definição")
    if not isinstance(data["steps"], list) or not data["steps"]:
        raise WorkflowError("'steps' deve ser uma lista não vazia")

    agents: dict[str, Agent] = {}
    for name, spec in data["agents"].items():
        spec = spec or {}  # "agente:" sem corpo no YAML vira None
        if not isinstance(spec, dict):
            raise WorkflowError(f"agente '{name}' deve ser um mapeamento")
        tools = _tool_list(spec.get("allowed_tools"), f"agente '{name}': allowed_tools")
        for t in tools:
            if t not in REGISTRY:
                raise WorkflowError(f"agente '{name}' referencia ferramenta desconhecida: {t}")
        agents[name] = Agent(
            name=name,
            role=spec.get("role", name),
            system_prompt=spec.get("system_prompt", ""),
            allowed_tools=tools,
        )

    steps: list[Step] = []
    seen: set[str] = set()
    for pos, spec in enumerate(data["steps"], start=1):
        if not isinstance(spec, dict):
            raise WorkflowError(f"passo #{pos} deve ser um mapeamento com 'id' e 'agent'")
        missing = [k for k in ("id", "agent") if not spec.get(k)]
        if missing:
            raise WorkflowError(f"passo #{pos} sem campo(s) obrigatório(s): {', '.join(missing)}")
        sid = spec["id"]
        if sid in seen:
            raise WorkflowError(f"id de passo duplicado: {sid}")
        seen.add(sid)
        if spec["agent"] not in agents:
            raise WorkflowError(f"passo '{sid}' usa agente desconhecido: {spec['agent']}")
        steps.append(Step(id=sid, agent=spec["agent"], prompt=spec.get("prompt", "")))

    approval = set(_tool_list(data.get("approval_required"), "approval_required"))
    for t in approval:
        if t not in REGISTRY:
            raise WorkflowError(f"approval_required referencia ferramenta desconhecida: {t}")

    return Workflow(
        name=data["name"],
        description=data.get("description", ""),
        agents=agents,
        steps=steps,
        approval_required=approval,
    )


_TPL = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")


def render(template: str, context: dict[str, Any]) -> str:
    """Substitui {{ caminho.para.valor }} usando o contexto da execução."""

    def lookup(match: re.Match[str]) -> str:
        cur: Any = context
        for part in match.group(1).split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return ""
        return cur if isinstance(cur, str) else json.dumps(cur, ensure_ascii=False)

    return _TPL.sub(lookup, template)
