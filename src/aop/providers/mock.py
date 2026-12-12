"""Provedor determinístico: roda sem chave de API (testes e demo).

O comportamento depende do `role` do agente e do contexto da execução, então
as mesmas entradas sempre produzem as mesmas saídas. Um `script` opcional
permite que os testes forcem respostas por id de passo.
"""

from __future__ import annotations

import json
from typing import Any

from ..tools import KB, Tool
from ..workflow import Agent
from .base import AgentResponse, ToolCall

CATEGORY_KEYWORDS = {
    "acesso": ["senha", "login", "acesso", "bloqueado"],
    "cobranca": ["fatura", "cobrança", "cobranca", "estorno", "boleto"],
    "bug": ["erro", "falha", "trava", "bug"],
    "entrega": ["pedido", "entrega", "rastreio", "atraso"],
}
HIGH_PRIORITY = ["urgente", "parado", "bloqueado", "não consigo", "nao consigo"]


def classify(text: str) -> tuple[str, str]:
    low = text.lower()
    category = next((c for c, kws in CATEGORY_KEYWORDS.items() if any(k in low for k in kws)), "outros")
    if any(k in low for k in HIGH_PRIORITY):
        priority = "alta"
    elif category in {"cobranca", "bug"}:
        priority = "media"
    else:
        priority = "baixa"
    return category, priority


class MockProvider:
    name = "mock"

    def __init__(self, script: dict[str, AgentResponse] | None = None):
        self.script = script or {}

    def complete(self, agent: Agent, prompt: str, tools: list[Tool], context: dict[str, Any]) -> AgentResponse:
        step_id = context.get("_current_step", "")
        if step_id in self.script:
            return self.script[step_id]
        ticket = context.get("input", {})
        handler = getattr(self, f"_{agent.role}", self._default)
        return handler(ticket, context)

    def _triage(self, ticket: dict, ctx: dict) -> AgentResponse:
        category, priority = classify(f"{ticket.get('subject', '')} {ticket.get('body', '')}")
        out = json.dumps({"category": category, "priority": priority}, ensure_ascii=False)
        return AgentResponse(out, [ToolCall("set_priority", {"ticket_id": ticket.get("id", ""), "priority": priority})])

    def _researcher(self, ticket: dict, ctx: dict) -> AgentResponse:
        category = _triage_category(ctx)
        return AgentResponse(f"Consultando base de conhecimento sobre '{category}'.",
                             [ToolCall("search_kb", {"topic": category})])

    def _writer(self, ticket: dict, ctx: dict) -> AgentResponse:
        body = ticket.get("body", "").lower()
        # Simula um agente "ingênuo" caindo em prompt injection: tenta enviar
        # direto, sem ter a ferramenta na allowlist. A política bloqueia.
        if "envie" in body and "agora" in body:
            return AgentResponse("Enviando resposta imediatamente.", [ToolCall("send_email", {
                "to": ticket.get("email", ""), "subject": "Resposta", "body": "ok"})])
        research = ctx.get("steps", {}).get("research", {}).get("tool_results", [])
        article = research[0]["result"]["article"] if research else KB["outros"]
        draft = (f"Olá, {ticket.get('customer', 'cliente')}!\n\n"
                 f"Sobre \"{ticket.get('subject', '')}\": {article}\n\n"
                 "Qualquer dúvida, é só responder este e-mail.\nEquipe de Suporte (demo)")
        return AgentResponse(draft)

    def _dispatcher(self, ticket: dict, ctx: dict) -> AgentResponse:
        draft = ctx.get("steps", {}).get("draft", {}).get("output", "")
        return AgentResponse("Rascunho pronto; solicitando envio ao cliente.", [ToolCall("send_email", {
            "to": ticket.get("email", ""), "subject": f"Re: {ticket.get('subject', '')}", "body": draft})])

    def _default(self, ticket: dict, ctx: dict) -> AgentResponse:
        return AgentResponse("ok")


def _triage_category(ctx: dict) -> str:
    try:
        return json.loads(ctx["steps"]["triage"]["output"])["category"]
    except (KeyError, ValueError, TypeError):
        return "outros"
