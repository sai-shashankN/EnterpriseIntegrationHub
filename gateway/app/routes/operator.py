from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import APIKeyAuth
from app.db.session import get_db_session
from app.models.ticket import Ticket, TicketStatus
from app.schemas.operator import EscalationResponse, OperatorApprovalRequest, OperatorReassignRequest
from app.schemas.ticket import TicketResponse
from app.services.audit import record_event
from app.services.sla_monitor import list_active_escalations


router = APIRouter(prefix="/api/v1/operator", tags=["operator"], dependencies=[Depends(APIKeyAuth())])


@router.post("/tickets/{ticket_id}/approve", response_model=TicketResponse)
async def approve_ticket(
    ticket_id: UUID,
    payload: OperatorApprovalRequest,
    session: AsyncSession = Depends(get_db_session),
) -> TicketResponse:
    ticket = await session.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found.")
    if ticket.status not in {TicketStatus.MANUAL_REVIEW, TicketStatus.ESCALATED}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ticket is not awaiting operator review.",
        )

    if payload.decision == "approve":
        if ticket.resolution_code or ticket.resolution_summary or ticket.resolved_at is not None:
            ticket.status = TicketStatus.RESOLVED
            ticket.resolved_at = ticket.resolved_at or datetime.now(UTC)
        else:
            ticket.status = TicketStatus.IN_PROGRESS
    else:
        ticket.status = TicketStatus.IN_PROGRESS

    await record_event(
        session=session,
        ticket_id=ticket.id,
        event_type="ticket.operator_decision",
        actor_type="operator",
        actor_id="support_operator",
        correlation_id=ticket.correlation_id,
        message=f"Operator decision recorded: {payload.decision}.",
        payload={
            "decision": payload.decision,
            "notes": payload.notes,
            "status": ticket.status.value,
        },
    )
    await session.commit()
    await session.refresh(ticket)
    return TicketResponse.model_validate(ticket)


@router.post("/tickets/{ticket_id}/reassign", response_model=TicketResponse)
async def reassign_ticket(
    ticket_id: UUID,
    payload: OperatorReassignRequest,
    session: AsyncSession = Depends(get_db_session),
) -> TicketResponse:
    ticket = await session.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found.")

    previous_team = ticket.assigned_team
    previous_module = ticket.assigned_module
    ticket.assigned_team = payload.assigned_team
    ticket.assigned_module = payload.assigned_module
    ticket.manual_override = True

    await record_event(
        session=session,
        ticket_id=ticket.id,
        event_type="ticket.reassigned",
        actor_type="operator",
        actor_id="support_operator",
        correlation_id=ticket.correlation_id,
        message="Ticket reassigned by operator.",
        payload={
            "previous_team": previous_team,
            "previous_module": previous_module,
            "assigned_team": payload.assigned_team,
            "assigned_module": payload.assigned_module,
            "reason": payload.reason,
        },
    )
    await session.commit()
    await session.refresh(ticket)
    return TicketResponse.model_validate(ticket)


@router.get("/escalations", response_model=list[EscalationResponse])
async def get_escalations(
    session: AsyncSession = Depends(get_db_session),
) -> list[EscalationResponse]:
    escalations = await list_active_escalations(session)
    return [EscalationResponse.model_validate(item) for item in escalations]
