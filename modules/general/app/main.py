from __future__ import annotations

from datetime import datetime, timezone
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import close_engine, get_db_session
from app.models import ExternalTicketLink, KnowledgeArticle, Ticket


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
    error_code: str | None = None
    error_message: str | None = None


class SearchKBPayload(BaseModel):
    query: str
    max_results: int = 5

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be empty")
        return value

    @field_validator("max_results")
    @classmethod
    def validate_max_results(cls, value: int) -> int:
        if value < 1 or value > 25:
            raise ValueError("max_results must be between 1 and 25")
        return value


class SuggestResolutionPayload(BaseModel):
    ticket_title: str
    ticket_description: str
    ticket_category: str

    @field_validator("ticket_title", "ticket_description", "ticket_category")
    @classmethod
    def reject_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("field must not be empty")
        return value


class ServiceNowLookupPayload(BaseModel):
    incident_number: str

    @field_validator("incident_number")
    @classmethod
    def validate_incident_number(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("incident_number must not be empty")
        return value


class GeneralExecutionError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def build_result(
    command: ModuleCommand,
    started_at: datetime,
    *,
    status: Literal["accepted", "completed", "failed", "manual_review"],
    artifacts: list[dict[str, Any]] | None = None,
    external_refs: list[dict[str, Any]] | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
) -> ModuleResult:
    finished_at = utcnow()
    return ModuleResult(
        command_id=command.command_id,
        status=status,
        started_at=started_at,
        finished_at=finished_at,
        duration_ms=max(int((finished_at - started_at).total_seconds() * 1000), 0),
        external_refs=external_refs or [],
        artifacts=artifacts or [],
        error_code=error_code,
        error_message=error_message,
    )


def score_text_match(*, query: str, values: str) -> int:
    query_terms = [token for token in query.lower().split() if token]
    haystack = values.lower()
    return sum(haystack.count(term) for term in query_terms)


async def search_kb(command: ModuleCommand, session: AsyncSession) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    payload = SearchKBPayload.model_validate(command.payload)
    pattern = f"%{payload.query.lower()}%"
    statement = (
        select(KnowledgeArticle)
        .where(
            or_(
                KnowledgeArticle.title.ilike(pattern),
                KnowledgeArticle.summary.ilike(pattern),
                KnowledgeArticle.body.ilike(pattern),
                KnowledgeArticle.category.ilike(pattern),
            )
        )
        .limit(payload.max_results * 3)
    )
    result = await session.execute(statement)
    matches = []
    for article in result.scalars():
        relevance = score_text_match(
            query=payload.query,
            values=" ".join([article.title, article.summary, article.body, article.category]),
        )
        matches.append(
            {
                "type": "knowledge_article",
                "article_id": article.id,
                "title": article.title,
                "summary": article.summary,
                "category": article.category,
                "relevance_score": relevance,
            }
        )
    matches.sort(key=lambda item: item["relevance_score"], reverse=True)
    trimmed = matches[: payload.max_results]
    external_refs = [{"system": "knowledge_article", "reference": article["article_id"]} for article in trimmed]
    return trimmed, external_refs


async def suggest_resolution(command: ModuleCommand, session: AsyncSession) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    payload = SuggestResolutionPayload.model_validate(command.payload)
    statement = (
        select(Ticket)
        .where(
            Ticket.category == payload.ticket_category,
            Ticket.status.in_(["resolved", "closed"]),
            Ticket.resolution_summary.is_not(None),
        )
        .limit(25)
    )
    result = await session.execute(statement)
    candidates = []
    for ticket in result.scalars():
        relevance = score_text_match(
            query=f"{payload.ticket_title} {payload.ticket_description}",
            values=" ".join(
                [
                    ticket.title,
                    ticket.description,
                    ticket.category or "",
                    ticket.resolution_summary or "",
                ]
            ),
        )
        candidates.append(
            {
                "type": "resolved_ticket_match",
                "ticket_id": ticket.id,
                "title": ticket.title,
                "category": ticket.category,
                "resolution_summary": ticket.resolution_summary,
                "relevance_score": relevance,
            }
        )
    candidates.sort(key=lambda item: (item["relevance_score"], item["ticket_id"]), reverse=True)
    trimmed = candidates[:3]
    external_refs = [{"system": "ticket", "reference": item["ticket_id"]} for item in trimmed]
    return trimmed, external_refs


async def servicenow_lookup(command: ModuleCommand, session: AsyncSession) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    payload = ServiceNowLookupPayload.model_validate(command.payload)
    statement = (
        select(ExternalTicketLink, Ticket)
        .join(Ticket, Ticket.id == ExternalTicketLink.ticket_id)
        .where(
            ExternalTicketLink.remote_version == payload.incident_number,
            ExternalTicketLink.system_name.ilike("servicenow"),
        )
        .limit(1)
    )
    result = await session.execute(statement)
    row = result.first()
    if row is None:
        raise GeneralExecutionError("servicenow_link_not_found", f"No ServiceNow link found for {payload.incident_number}")
    link, ticket = row
    artifacts = [
        {
            "type": "servicenow_lookup",
            "incident_number": payload.incident_number,
            "ticket_id": ticket.id,
            "ticket_title": ticket.title,
            "ticket_status": ticket.status,
            "sync_state": link.sync_state,
            "direction": link.direction,
        }
    ]
    external_refs = [
        {"system": "servicenow", "reference": payload.incident_number},
        {"system": "ticket", "reference": ticket.id},
    ]
    return artifacts, external_refs


async def execute_domain_command(
    command: ModuleCommand,
    session: AsyncSession,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if command.action == "search_kb":
        return await search_kb(command, session)
    if command.action == "suggest_resolution":
        return await suggest_resolution(command, session)
    if command.action == "servicenow_lookup":
        return await servicenow_lookup(command, session)
    raise GeneralExecutionError("unsupported_action", f"Unsupported general action: {command.action}")


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        yield
    finally:
        await close_engine()


app = FastAPI(
    title="Enterprise Integration Hub General Module",
    version=get_settings().app_version,
    lifespan=lifespan,
)


@app.get("/health")
async def health() -> dict[str, str]:
    settings = get_settings()
    return {"status": "ok", "service": settings.service_name, "version": settings.app_version}


@app.post("/api/v1/commands", response_model=ModuleResult)
async def execute_command(
    command: ModuleCommand,
    session: AsyncSession = Depends(get_db_session),
) -> ModuleResult:
    started_at = utcnow()
    try:
        artifacts, external_refs = await execute_domain_command(command, session)
        return build_result(
            command,
            started_at,
            status="completed",
            artifacts=artifacts,
            external_refs=external_refs,
        )
    except ValidationError as exc:
        return build_result(
            command,
            started_at,
            status="failed",
            error_code="validation_error",
            error_message=str(exc),
        )
    except GeneralExecutionError as exc:
        return build_result(
            command,
            started_at,
            status="failed",
            error_code=exc.code,
            error_message=exc.message,
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8004)
