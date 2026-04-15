from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class OperatorApprovalRequest(BaseModel):
    decision: Literal["approve", "reject"]
    notes: str | None = None


class OperatorReassignRequest(BaseModel):
    assigned_team: str
    assigned_module: str
    reason: str


class EscalationResponse(BaseModel):
    ticket_id: str
    title: str
    priority: str | None
    status: str
    assigned_team: str | None
    assigned_module: str | None
    escalation_level: int
    breach_types: list[str]
    response_due_at: datetime
    resolution_due_at: datetime
    response_breached_at: datetime | None
    resolution_breached_at: datetime | None
    last_evaluated_at: datetime

    model_config = ConfigDict(from_attributes=True)
