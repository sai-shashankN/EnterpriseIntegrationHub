from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ModuleCommand(BaseModel):
    command_id: str
    ticket_id: str
    correlation_id: str
    module: str
    action: str
    requested_by: str
    attempt: int
    dry_run: bool
    payload: dict[str, Any]


class ModuleResult(BaseModel):
    command_id: str
    status: Literal["accepted", "completed", "failed", "manual_review"]
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int
    external_refs: list[dict[str, Any]] = Field(default_factory=list)
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
    error_code: str | None
    error_message: str | None

    model_config = ConfigDict(from_attributes=True)
