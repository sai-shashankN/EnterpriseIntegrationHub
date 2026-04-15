from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import APIKeyAuth
from app.config import get_settings
from app.db.session import get_db_session
from app.models.external_link import ExternalTicketLink
from app.schemas.servicenow import ExternalTicketLinkResponse
from app.services.n8n_dispatcher import schedule_ticket_dispatch
from app.services.servicenow import import_servicenow_incident, poll_servicenow_incidents


router = APIRouter(prefix="/api/v1/servicenow", tags=["servicenow"])


@router.post(
    "/webhook",
    dependencies=[Depends(APIKeyAuth())],
)
async def servicenow_webhook(
    payload: dict,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str | bool]:
    _ensure_servicenow_enabled()

    runtime_config = request.app.state.runtime_config
    async with session.begin():
        ticket, created = await import_servicenow_incident(
            payload=payload,
            runtime_config=runtime_config,
            session=session,
        )
    if created:
        schedule_ticket_dispatch(
            webhook_url=get_settings().n8n_webhook_url,
            ticket_id=ticket.id,
            workflow_run_id=getattr(ticket, "_workflow_run_id", None),
            correlation_id=ticket.correlation_id,
            category=ticket.category,
            priority=ticket.priority,
            assigned_module=ticket.assigned_module,
        )

    return {"ticket_id": str(ticket.id), "created": created}


@router.post(
    "/sync",
    dependencies=[Depends(APIKeyAuth())],
)
async def trigger_servicenow_sync(
    since_minutes: int = Query(default=60, ge=1, le=1440),
) -> dict[str, object]:
    _ensure_servicenow_enabled()

    since = datetime.now(UTC) - timedelta(minutes=since_minutes)
    imported = await poll_servicenow_incidents(since)
    return {"count": len(imported), "results": imported}


@router.get(
    "/links",
    response_model=list[ExternalTicketLinkResponse],
    dependencies=[Depends(APIKeyAuth())],
)
async def list_servicenow_links(
    session: AsyncSession = Depends(get_db_session),
) -> list[ExternalTicketLinkResponse]:
    query = (
        select(ExternalTicketLink)
        .where(ExternalTicketLink.system_name == "servicenow")
        .order_by(ExternalTicketLink.ticket_id.asc())
    )
    links = (await session.scalars(query)).all()
    return [ExternalTicketLinkResponse.model_validate(link) for link in links]


def _ensure_servicenow_enabled() -> None:
    settings = get_settings()
    if not settings.servicenow_sync_enabled or not settings.servicenow_instance_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ServiceNow integration is disabled.",
        )
