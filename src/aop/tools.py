"""Ferramentas simuladas que os agentes podem chamar.

Todas são determinísticas e não tocam em sistemas externos: o "envio" de
e-mail apenas grava um registro na tabela `outbox` do SQLite.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

KB = {
    "acesso": "Para redefinir a senha, use a opção 'Esqueci minha senha' na tela de login.",
    "cobranca": "Faturas ficam disponíveis no painel em Conta > Faturas; estornos levam até 7 dias úteis.",
    "bug": "Registramos o comportamento e nossa equipe técnica vai analisar; envie prints se possível.",
    "entrega": "O rastreio do pedido aparece em Meus Pedidos assim que a transportadora coleta o pacote.",
    "outros": "Recebemos sua mensagem e um atendente vai retornar em breve.",
}


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    fn: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]


def _search_kb(args: dict[str, Any], env: dict[str, Any]) -> dict[str, Any]:
    topic = str(args.get("topic", "outros")).lower()
    return {"topic": topic, "article": KB.get(topic, KB["outros"])}


def _set_priority(args: dict[str, Any], env: dict[str, Any]) -> dict[str, Any]:
    prio = args.get("priority")
    if prio not in {"baixa", "media", "alta"}:
        raise ValueError(f"prioridade inválida: {prio}")
    return {"ticket_id": args.get("ticket_id"), "priority": prio, "status": "atualizado"}


def _send_email(args: dict[str, Any], env: dict[str, Any]) -> dict[str, Any]:
    store = env.get("store")
    msg_id = None
    if store is not None:
        msg_id = store.add_outbox(env.get("run_id", ""), args.get("to", ""), args.get("subject", ""), args.get("body", ""))
    return {"status": "enviado (simulado)", "message_id": msg_id, "to": args.get("to")}


def _schema(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


REGISTRY: dict[str, Tool] = {
    "search_kb": Tool(
        "search_kb",
        "Busca um artigo da base de conhecimento pelo tópico do ticket.",
        _schema({"topic": {"type": "string", "enum": list(KB)}}, ["topic"]),
        _search_kb,
    ),
    "set_priority": Tool(
        "set_priority",
        "Define a prioridade de um ticket (baixa, media ou alta).",
        _schema(
            {"ticket_id": {"type": "string"}, "priority": {"type": "string", "enum": ["baixa", "media", "alta"]}},
            ["ticket_id", "priority"],
        ),
        _set_priority,
    ),
    "send_email": Tool(
        "send_email",
        "Envia um e-mail ao cliente (ação sensível; simulada).",
        _schema(
            {"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}},
            ["to", "subject", "body"],
        ),
        _send_email,
    ),
}


_JSON_TYPES = {"string": str, "object": dict}


def validate_args(tool: Tool, args: Any) -> list[str]:
    """Confere `args` contra o `input_schema` da ferramenta (subconjunto de JSON Schema usado aqui:
    `required`, `additionalProperties: false`, `type` string/object e `enum`).

    O modelo pode gerar argumentos fora do schema; sem esta checagem, um `send_email` sem `to`
    ia para a fila de aprovação e era "enviado" para um destinatário vazio.
    """
    if not isinstance(args, dict):
        return [f"argumentos devem ser um objeto, recebido {type(args).__name__}"]
    schema = tool.input_schema
    props: dict[str, Any] = schema.get("properties", {})
    errors = [f"campo obrigatório ausente: {k}" for k in schema.get("required", []) if k not in args]
    if schema.get("additionalProperties") is False:
        errors += [f"campo não permitido: {k}" for k in args if k not in props]
    for key, value in args.items():
        spec = props.get(key)
        if not spec:
            continue
        expected = _JSON_TYPES.get(spec.get("type", ""))
        if expected and not isinstance(value, expected):
            errors.append(f"{key}: esperado {spec['type']}, recebido {type(value).__name__}")
        elif "enum" in spec and value not in spec["enum"]:
            errors.append(f"{key}: {value!r} fora de {spec['enum']}")
    return errors


def execute_tool(name: str, args: dict[str, Any], env: dict[str, Any]) -> dict[str, Any]:
    return REGISTRY[name].fn(args, env)
