from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.ticket import ClassificationSource, TicketStatus


class TicketIntakeRequest(BaseModel):
    source_system: str
    source_record_id: str
    idempotency_key: str
    correlation_id: str
    requester_name: str
    requester_email: str
    requester_department: str
    title: str
    description: str
    requested_service: str
    priority_hint: str | None = None
    attachments_metadata: list[dict[str, Any]] = Field(default_factory=list)
    external_refs: list[dict[str, Any]] = Field(default_factory=list)


class TicketResponse(BaseModel):
    id: UUID
    tenant_key: str
    source_system: str
    source_record_id: str
    idempotency_key: str
    correlation_id: str
    requester_name: str
    requester_email: str
    requester_employee_id: str | None
    requester_department: str
    title: str
    description: str
    requested_service: str
    category: str | None
    subcategory: str | None
    priority: str | None
    classification_source: ClassificationSource | None
    severity_reason: str | None
    assigned_team: str | None
    assigned_module: str | None
    status: TicketStatus
    manual_override: bool
    routing_policy_version: str | None
    resolution_code: str | None
    resolution_summary: str | None
    first_response_at: datetime | None
    response_due_at: datetime | None
    resolution_due_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TicketResolveRequest(BaseModel):
    resolution_code: str
    resolution_notes: str | None = None
