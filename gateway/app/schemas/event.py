from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.event import EventVisibility


class EventCreate(BaseModel):
    event_type: str
    actor_type: str
    actor_id: str | None = None
    correlation_id: str
    causation_id: str | None = None
    message: str | None = None
    payload_json: dict[str, Any] | list[Any] | None = None
    visibility: EventVisibility = EventVisibility.INTERNAL


class EventResponse(BaseModel):
    id: UUID
    ticket_id: UUID
    event_type: str
    actor_type: str
    actor_id: str | None
    correlation_id: str
    causation_id: str | None
    message: str | None
    payload_json: dict[str, Any] | list[Any] | None
    visibility: EventVisibility
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkflowCallbackRequest(BaseModel):
    status: str
    error_code: str | None = None
    error_message: str | None = None
