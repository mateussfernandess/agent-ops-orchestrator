"""Camada de provedores de LLM plugável."""

from __future__ import annotations

import os

from .base import AgentResponse, LLMProvider, ToolCall
from .mock import MockProvider

__all__ = ["AgentResponse", "LLMProvider", "ToolCall", "MockProvider", "get_provider"]


def get_provider(name: str | None = None) -> LLMProvider:
    """Retorna o provedor pedido. `auto` usa Anthropic só se ANTHROPIC_API_KEY existir."""
    name = (name or os.environ.get("AOP_PROVIDER") or "auto").lower()
    if name == "auto":
        name = "anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "mock"
    if name == "mock":
        return MockProvider()
    if name == "anthropic":
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError("provedor anthropic exige ANTHROPIC_API_KEY no ambiente")
        from .anthropic_provider import AnthropicProvider

        return AnthropicProvider()
    raise ValueError(f"provedor desconhecido: {name}")
