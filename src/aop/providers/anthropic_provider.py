"""Provedor Anthropic (Claude) via SDK oficial `anthropic`, com tool use.

O orquestrador controla o loop: cada passo faz uma chamada ao modelo, e as
chamadas de ferramenta retornadas passam pela política e pela aprovação
humana antes de executar.
"""

from __future__ import annotations

import os
from typing import Any

from ..tools import Tool
from ..workflow import Agent
from .base import AgentResponse, ToolCall

DEFAULT_MODEL = "claude-sonnet-5-5"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, client: Any = None, model: str | None = None, max_tokens: int = 16000):
        if client is None:
            import anthropic

            client = anthropic.Anthropic()  # lê ANTHROPIC_API_KEY do ambiente
        self.client = client
        self.model = model or os.environ.get("AOP_MODEL", DEFAULT_MODEL)
        self.max_tokens = max_tokens

    def complete(self, agent: Agent, prompt: str, tools: list[Tool], context: dict[str, Any]) -> AgentResponse:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": agent.system_prompt,
            "messages": [{"role": "user", "content": prompt}],
            # Se um classificador de segurança recusar, o servidor tenta um modelo de fallback.
            "betas": ["server-side-fallback-2026-07-01"],
            "fallbacks": "default",
        }
        if tools:
            kwargs["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema, "strict": True}
                for t in tools
            ]
        response = self.client.beta.messages.create(**kwargs)

        meta = {"model": getattr(response, "model", self.model), "stop_reason": response.stop_reason}
        if response.stop_reason == "refusal":
            return AgentResponse("[resposta recusada pelo modelo]", [], meta)

        texts: list[str] = []
        calls: list[ToolCall] = []
        for block in response.content:
            if block.type == "text":
                texts.append(block.text)
            elif block.type == "tool_use":
                calls.append(ToolCall(block.name, dict(block.input)))
        return AgentResponse("\n".join(texts).strip(), calls, meta)
