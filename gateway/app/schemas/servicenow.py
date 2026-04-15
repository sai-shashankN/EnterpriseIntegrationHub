from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ExternalTicketLinkResponse(BaseModel):
    id: UUID
    ticket_id: UUID
    system_name: str
    external_id: str | None
    direction: str
    sync_state: str
    remote_version: str | None
    last_sync_at: datetime | None

    model_config = ConfigDict(from_attributes=True)
