from __future__ import annotations

import re
import uuid
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agentops.foundry import FoundryDiagnosisClient
from app.agentops.observability import observed_node
from app.agentops.tools import (
    check_service_health,
    isolate_device,
    refresh_vpn_profile,
    reset_password,
    restart_service,
    search_policy,
)
from app.config import Settings


class AgentState(TypedDict, total=False):
    trace_id: str
    employee_id: str
    query: str
    affected_system: str
    severity: str
    category: str
    policy_hits: list[dict[str, Any]]
    diagnosis: str
    diagnosis_confidence: float
    proposed_action: str
    risk_level: str
    approval_required: bool
    approval_granted: bool
    approved_by: str | None
    status: str
    result: dict[str, Any]
    spans: list[dict[str, Any]]
    model_backend: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    error: str


class ITSupportWorkflow:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.foundry = FoundryDiagnosisClient(settings)
        self.graph = self._build()

    @observed_node("classify")
    def classify(self, state: AgentState) -> dict[str, Any]:
        query = state["query"].casefold()
        if any(word in query for word in ("phishing", "malware", "compromised", "stolen", "breach")):
            category = "security"
        elif any(word in query for word in ("password", "login", "locked", "mfa", "access")):
            category = "access"
        elif any(word in query for word in ("vpn", "wifi", "network", "remote")):
            category = "network"
        elif any(word in query for word in ("outage", "restart", "server", "service", "unavailable")):
            category = "operations"
        else:
            category = "general"
        return {"category": category, "status": "classified"}

    @observed_node("retrieve_policy")
    def retrieve_policy(self, state: AgentState) -> dict[str, Any]:
        hits = search_policy(f"{state['category']} {state['query']}", limit=3)
        return {"policy_hits": hits, "status": "policy_retrieved"}

    @observed_node("diagnose")
    def diagnose(self, state: AgentState) -> dict[str, Any]:
        query = state["query"].casefold()
        deterministic = {
            "security": "Possible security compromise; isolate risk and escalate to Security Operations.",
            "access": "Identity access failure; use verified self-service recovery without handling secrets.",
            "network": "Remote access failure; verify device compliance before refreshing the managed profile.",
            "operations": "Service degradation; capture health evidence and gate production remediation.",
            "general": "Unclassified IT request; route to the general support queue with the retrieved policy context.",
        }[state["category"]]
        backend = "deterministic"
        input_tokens = 0
        output_tokens = 0
        diagnosis = deterministic
        confidence = 0.9 if state["category"] != "general" else 0.55
        if self.settings.agentops_backend == "foundry":
            try:
                model = self.foundry.diagnose(
                    query=state["query"],
                    affected_system=state["affected_system"],
                    severity=state["severity"],
                    policies=state.get("policy_hits", []),
                )
                diagnosis = model.diagnosis
                confidence = model.confidence
                input_tokens = model.input_tokens
                output_tokens = model.output_tokens
                backend = model.backend
            except Exception as exc:
                backend = "deterministic-fallback"
                diagnosis = f"{deterministic} Foundry fallback reason: {type(exc).__name__}."
        cost = (
            input_tokens * self.settings.agentops_estimated_input_cost_per_million
            + output_tokens * self.settings.agentops_estimated_output_cost_per_million
        ) / 1_000_000
        return {
            "diagnosis": diagnosis,
            "diagnosis_confidence": confidence,
            "model_backend": backend,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "estimated_cost_usd": round(cost, 8),
            "status": "diagnosed",
        }

    @observed_node("propose_action")
    def propose_action(self, state: AgentState) -> dict[str, Any]:
        query = state["query"].casefold()
        if state["category"] == "security":
            action = "isolate_device"
        elif state["category"] == "access" and re.search(r"password|locked|login", query):
            action = "reset_password"
        elif state["category"] == "network":
            action = "refresh_vpn_profile"
        elif state["category"] == "operations" and re.search(r"restart|outage|unavailable", query):
            action = "restart_service"
        else:
            action = "route_to_support"
        return {"proposed_action": action, "status": "action_proposed"}

    @observed_node("risk_gate")
    def risk_gate(self, state: AgentState) -> dict[str, Any]:
        high_risk_actions = {"restart_service", "isolate_device"}
        approval_required = state["proposed_action"] in high_risk_actions
        if state["severity"] == "P1" and state["proposed_action"] == "restart_service":
            approval_required = True
        return {
            "risk_level": "high" if approval_required else "low",
            "approval_required": approval_required,
            "status": "risk_assessed",
        }

    def approval_route(self, state: AgentState) -> Literal["await_approval", "execute"]:
        if state.get("approval_required") and not state.get("approval_granted"):
            return "await_approval"
        return "execute"

    @observed_node("await_approval")
    def await_approval(self, state: AgentState) -> dict[str, Any]:
        return {
            "status": "awaiting_approval",
            "result": {
                "message": "A named human approver is required before the proposed action can run.",
                "proposed_action": state["proposed_action"],
                "policy_ids": [item["policy_id"] for item in state.get("policy_hits", [])],
            },
        }

    @observed_node("execute")
    def execute(self, state: AgentState) -> dict[str, Any]:
        action = state["proposed_action"]
        approved_by = state.get("approved_by")
        if action == "reset_password":
            result = reset_password(state["employee_id"], mfa_verified=True)
        elif action == "refresh_vpn_profile":
            result = refresh_vpn_profile(state["employee_id"], device_compliant=True)
        elif action == "restart_service":
            result = restart_service(state["affected_system"], approved_by)
        elif action == "isolate_device":
            result = isolate_device(state["employee_id"], approved_by)
        else:
            result = {
                "status": "queued",
                "queue": "general_it_support",
                "health": check_service_health(state["affected_system"]),
            }
        return {"result": result, "status": "completed" if result["status"] != "blocked" else "blocked"}

    @observed_node("finalize")
    def finalize(self, state: AgentState) -> dict[str, Any]:
        result = dict(state.get("result", {}))
        result["diagnosis"] = state["diagnosis"]
        result["policy_citations"] = [
            {"policy_id": hit["policy_id"], "version": hit["version"]} for hit in state.get("policy_hits", [])
        ]
        result["model_backend"] = state.get("model_backend", "deterministic")
        return {"result": result, "status": state.get("status", "completed")}

    def _build(self):
        graph = StateGraph(AgentState)
        graph.add_node("classify", self.classify)
        graph.add_node("retrieve_policy", self.retrieve_policy)
        graph.add_node("diagnose", self.diagnose)
        graph.add_node("propose_action", self.propose_action)
        graph.add_node("risk_gate", self.risk_gate)
        graph.add_node("await_approval", self.await_approval)
        graph.add_node("execute", self.execute)
        graph.add_node("finalize", self.finalize)
        graph.add_edge(START, "classify")
        graph.add_edge("classify", "retrieve_policy")
        graph.add_edge("retrieve_policy", "diagnose")
        graph.add_edge("diagnose", "propose_action")
        graph.add_edge("propose_action", "risk_gate")
        graph.add_conditional_edges(
            "risk_gate",
            self.approval_route,
            {"await_approval": "await_approval", "execute": "execute"},
        )
        graph.add_edge("await_approval", END)
        graph.add_edge("execute", "finalize")
        graph.add_edge("finalize", END)
        return graph.compile()

    def invoke(
        self,
        *,
        employee_id: str,
        query: str,
        affected_system: str,
        severity: str,
        trace_id: str | None = None,
        approval_granted: bool = False,
        approved_by: str | None = None,
    ) -> AgentState:
        return self.graph.invoke(
            {
                "trace_id": trace_id or uuid.uuid4().hex,
                "employee_id": employee_id,
                "query": query,
                "affected_system": affected_system,
                "severity": severity,
                "approval_granted": approval_granted,
                "approved_by": approved_by,
                "spans": [],
                "model_backend": "deterministic",
                "input_tokens": 0,
                "output_tokens": 0,
                "estimated_cost_usd": 0.0,
            }
        )
