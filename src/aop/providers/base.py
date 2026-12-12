from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from ..tools import Tool
from ..workflow import Agent


@dataclass
class ToolCall:
    name: str
    input: dict[str, Any]


@dataclass
class AgentResponse:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


class LLMProvider(Protocol):
    name: str

    def complete(self, agent: Agent, prompt: str, tools: list[Tool], context: dict[str, Any]) -> AgentResponse:
        ...
