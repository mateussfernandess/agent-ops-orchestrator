"""Orquestrador: executa passos, aplica a política de ferramentas, pausa em
pontos de controle e retoma após decisão humana. Estado em SQLite."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from .providers import LLMProvider, get_provider
from .store import Store
from .tools import REGISTRY, execute_tool, validate_args
from .workflow import Workflow, load_workflow, render

TERMINAL = {"completed", "rejected", "failed"}


class Orchestrator:
    def __init__(self, store: Store, provider: LLMProvider | None = None):
        self.store = store
        self._provider = provider

    def provider_for(self, name: str | None = None) -> LLMProvider:
        if self._provider is None:
            self._provider = get_provider(name)
        return self._provider

    # ------------------------------------------------------------------ API
    def start(self, workflow_path: str | Path, payload: dict[str, Any]) -> dict:
        wf = load_workflow(workflow_path)
        provider = self.provider_for()
        ctx: dict[str, Any] = {"input": payload, "steps": {}}
        run_id = self.store.create_run(wf.name, str(Path(workflow_path).resolve()), provider.name, ctx)
        self.store.log(run_id, "run_started", input=payload,
                       details={"workflow": wf.name, "provider": provider.name})
        self._advance(run_id, wf, ctx, 0)
        return self.store.get_run(run_id)

    def decide(self, approval_id: str, approve: bool, by: str, reason: str | None = None) -> dict:
        appr = self.store.get_approval(approval_id)
        if appr is None:
            raise ValueError(f"aprovação inexistente: {approval_id}")
        run = self.store.get_run(appr["run_id"])
        if appr["status"] != "pending" or run["status"] != "waiting_approval":
            raise ValueError(f"aprovação {approval_id} não está pendente")
        if not by.strip():
            raise ValueError("informe quem está decidindo (--by)")

        self.store.decide_approval(approval_id, "approved" if approve else "rejected", by, reason)
        wf = load_workflow(run["workflow_path"])
        ctx = run["context"]
        common = dict(step_id=appr["step_id"], agent=appr["agent"], tool=appr["tool"],
                      tool_input=appr["tool_input"], approved_by=by,
                      details={"approval_id": approval_id, "reason": reason})
        if approve:
            self.store.log(run["id"], "approval_granted", **common)
            ctx["pending"][0]["approved_by"] = by
            ctx.pop("pending_approval", None)
            self._advance(run["id"], wf, ctx, run["current_step"])
        else:
            self.store.log(run["id"], "approval_rejected", **common)
            call = ctx["pending"].pop(0)
            ctx["steps"][appr["step_id"]]["tool_results"].append(
                {"tool": call["name"], "input": call["input"], "result": {"error": "rejeitado por " + by}})
            ctx.pop("pending", None)
            ctx.pop("pending_approval", None)
            self.store.update_run(run["id"], status="rejected", current_step=run["current_step"], context=ctx)
            self.store.log(run["id"], "run_finished", output="rejected")
        return self.store.get_run(run["id"])

    # ------------------------------------------------------------ internals
    def _advance(self, run_id: str, wf: Workflow, ctx: dict[str, Any], idx: int) -> None:
        provider = self.provider_for()
        while idx < len(wf.steps):
            step = wf.steps[idx]
            agent = wf.agents[step.agent]
            pending = ctx.get("pending")
            if pending is None:
                prompt = render(step.prompt, ctx)
                ctx["_current_step"] = step.id
                tools = [REGISTRY[t] for t in agent.allowed_tools]
                try:
                    resp = provider.complete(agent, prompt, tools, ctx)
                except Exception as exc:  # falha do provedor: registra e encerra
                    self.store.log(run_id, "step_failed", step_id=step.id, agent=agent.name, input=prompt,
                                   details={"error": repr(exc)})
                    self.store.update_run(run_id, status="failed", current_step=idx, context=ctx)
                    return
                self.store.log(run_id, "agent_output", step_id=step.id, agent=agent.name, input=prompt,
                               output=resp.text, details={"tool_calls": [asdict(c) for c in resp.tool_calls],
                                                          "provider": provider.name, **resp.meta})
                ctx["steps"][step.id] = {"output": resp.text, "tool_results": []}
                pending = [{"name": c.name, "input": c.input} for c in resp.tool_calls]
                ctx["pending"] = pending

            while pending:
                call = pending[0]
                results = ctx["steps"][step.id]["tool_results"]
                if call["name"] not in agent.allowed_tools:
                    self.store.log(run_id, "tool_denied", step_id=step.id, agent=agent.name, tool=call["name"],
                                   tool_input=call["input"],
                                   details={"reason": "ferramenta fora da allowlist do agente",
                                            "allowed_tools": agent.allowed_tools})
                    results.append({"tool": call["name"], "input": call["input"],
                                    "result": {"error": "negado pela política"}})
                    pending.pop(0)
                    continue
                # Argumentos fora do schema: falha antes de pedir aprovação ou executar.
                invalid = validate_args(REGISTRY[call["name"]], call["input"])
                if invalid:
                    result = {"error": "argumentos inválidos: " + "; ".join(invalid)}
                    self.store.log(run_id, "tool_failed", step_id=step.id, agent=agent.name, tool=call["name"],
                                   tool_input=call["input"], output=result,
                                   details={"reason": "argumentos fora do input_schema", "errors": invalid})
                    results.append({"tool": call["name"], "input": call["input"], "result": result})
                    pending.pop(0)
                    continue
                if call["name"] in wf.approval_required and not call.get("approved_by"):
                    appr_id = self.store.create_approval(run_id, step.id, agent.name, call["name"], call["input"])
                    ctx["pending_approval"] = appr_id
                    self.store.log(run_id, "approval_requested", step_id=step.id, agent=agent.name,
                                   tool=call["name"], tool_input=call["input"], details={"approval_id": appr_id})
                    self.store.update_run(run_id, status="waiting_approval", current_step=idx, context=ctx)
                    return
                try:
                    result = execute_tool(call["name"], call["input"], {"store": self.store, "run_id": run_id})
                    event = "tool_called"
                except Exception as exc:
                    result, event = {"error": str(exc)}, "tool_failed"
                self.store.log(run_id, event, step_id=step.id, agent=agent.name, tool=call["name"],
                               tool_input=call["input"], output=result, approved_by=call.get("approved_by"))
                results.append({"tool": call["name"], "input": call["input"], "result": result})
                pending.pop(0)

            ctx.pop("pending", None)
            idx += 1
            self.store.update_run(run_id, status="running", current_step=idx, context=ctx)

        ctx.pop("_current_step", None)
        self.store.update_run(run_id, status="completed", current_step=idx, context=ctx)
        self.store.log(run_id, "run_finished", output="completed")
