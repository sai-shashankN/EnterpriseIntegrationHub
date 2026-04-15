from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import APIKeyAuth
from app.config import get_settings
from app.db.session import get_db_session
from app.models.ticket import Ticket, TicketStatus
from app.schemas.ticket import TicketIntakeRequest, TicketResolveRequest, TicketResponse
from app.services.audit import record_event
from app.services.n8n_dispatcher import schedule_ticket_dispatch
from app.services.notifications import notify_ticket_created, notify_ticket_resolved
from app.services.resolution_workflow import schedule_resolution_artifacts
from app.services.servicenow import create_outbound_link, schedule_servicenow_outbound_sync
from app.services.ticket_intake import (
    create_ticket_record,
    should_schedule_servicenow_outbound,
    transition_ticket_status,
)


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/tickets", tags=["tickets"])


@router.post(
    "",
    response_model=TicketResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(APIKeyAuth())],
)
async def create_ticket(
    payload: TicketIntakeRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> TicketResponse:
    runtime_config = request.app.state.runtime_config
    try:
        async with session.begin():
            ticket = await create_ticket_record(
                payload=payload,
                session=session,
                runtime_config=runtime_config,
            )
            if should_schedule_servicenow_outbound(ticket):
                await create_outbound_link(session=session, ticket_id=ticket.id)
    except IntegrityError as exc:
        await session.rollback()
        logger.warning(
            "ticket.create.conflict",
            extra={"hub_module": "gateway", "action": "ticket_create"},
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate ticket submission for source system and idempotency key.",
        ) from exc

    await session.refresh(ticket)
    schedule_ticket_dispatch(
        webhook_url=get_settings().n8n_webhook_url,
        ticket_id=ticket.id,
        workflow_run_id=getattr(ticket, "_workflow_run_id", None),
        correlation_id=ticket.correlation_id,
        category=ticket.category,
        priority=ticket.priority,
        assigned_module=ticket.assigned_module,
    )
    if should_schedule_servicenow_outbound(ticket):
        schedule_servicenow_outbound_sync(ticket.id)
    await notify_ticket_created(ticket)
    return TicketResponse.model_validate(ticket)


@router.get(
    "/{ticket_id}",
    response_model=TicketResponse,
    dependencies=[Depends(APIKeyAuth())],
)
async def get_ticket(
    ticket_id: UUID,
    session: AsyncSession = Depends(get_db_session),
) -> TicketResponse:
    ticket = await session.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found.")
    return TicketResponse.model_validate(ticket)


@router.get(
    "",
    response_model=list[TicketResponse],
    dependencies=[Depends(APIKeyAuth())],
)
async def list_tickets(
    status_filter: TicketStatus | None = Query(default=None, alias="status"),
    assigned_team: str | None = None,
    priority: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db_session),
) -> list[TicketResponse]:
    query = select(Ticket).order_by(Ticket.created_at.desc()).offset(offset).limit(limit)

    if status_filter is not None:
        query = query.where(Ticket.status == status_filter)
    if assigned_team is not None:
        query = query.where(Ticket.assigned_team == assigned_team)
    if priority is not None:
        query = query.where(Ticket.priority == priority)

    tickets = (await session.scalars(query)).all()
    return [TicketResponse.model_validate(ticket) for ticket in tickets]


@router.post(
    "/{ticket_id}/resolve",
    response_model=TicketResponse,
    dependencies=[Depends(APIKeyAuth())],
)
async def resolve_ticket(
    ticket_id: UUID,
    payload: TicketResolveRequest,
    session: AsyncSession = Depends(get_db_session),
) -> TicketResponse:
    ticket = await session.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found.")

    if ticket.status not in {
        TicketStatus.IN_PROGRESS,
        TicketStatus.WAITING_ON_EXTERNAL,
        TicketStatus.ESCALATED,
        TicketStatus.MANUAL_REVIEW,
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ticket is not in a resolvable status.",
        )

    ticket.resolution_code = payload.resolution_code
    resolved_at = datetime.now(UTC)
    ticket.resolved_at = resolved_at
    if payload.resolution_notes:
        await record_event(
            session=session,
            ticket_id=ticket.id,
            event_type="ticket.resolution_notes_added",
            message="Resolution notes added.",
            correlation_id=ticket.correlation_id,
            payload={"resolution_notes": payload.resolution_notes},
        )
    await transition_ticket_status(
        session=session,
        ticket=ticket,
        new_status=TicketStatus.RESOLVED,
        correlation_id=ticket.correlation_id,
        payload={"resolution_code": payload.resolution_code, "resolved_at": resolved_at.isoformat()},
    )
    await session.commit()
    await session.refresh(ticket)
    schedule_resolution_artifacts(ticket.id)
    await notify_ticket_resolved(ticket)
    return TicketResponse.model_validate(ticket)
