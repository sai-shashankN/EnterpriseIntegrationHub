from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AgentRunRequest(BaseModel):
    employee_id: str = Field(min_length=2, max_length=100)
    query: str = Field(min_length=5, max_length=4000)
    affected_system: str = Field(default="unknown", min_length=2, max_length=255)
    severity: Literal["P1", "P2", "P3", "P4"] = "P3"


class AgentApprovalRequest(BaseModel):
    reviewer: str = Field(min_length=2, max_length=255)
    decision: Literal["approve", "deny"]
    notes: str = Field(default="", max_length=2000)


class AgentSpanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    trace_id: str
    node_name: str
    status: str
    duration_ms: int
    input_json: dict[str, Any]
    output_json: dict[str, Any]
    attributes_json: dict[str, Any]
    started_at: datetime
    finished_at: datetime


class AgentRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    trace_id: str
    employee_id: str
    query: str
    affected_system: str
    severity: str
    status: str
    category: str | None
    policy_hits: list[dict[str, Any]]
    diagnosis: str | None
    proposed_action: str | None
    risk_level: str | None
    approval_required: bool
    approved_by: str | None
    approval_notes: str | None
    result_json: dict[str, Any]
    model_backend: str
    prompt_version: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    total_latency_ms: int
    started_at: datetime
    finished_at: datetime | None
    spans: list[AgentSpanResponse] = Field(default_factory=list)
