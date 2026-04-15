from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import APIKeyAuth
from app.db.session import get_db_session
from app.models.event import TicketEvent
from app.models.ticket import Ticket
from app.schemas.event import EventCreate, EventResponse


router = APIRouter(prefix="/api/v1/tickets", tags=["events"])


@router.post(
    "/{ticket_id}/events",
    response_model=EventResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(APIKeyAuth())],
)
async def create_ticket_event(
    ticket_id: UUID,
    payload: EventCreate,
    session: AsyncSession = Depends(get_db_session),
) -> EventResponse:
    ticket = await session.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found.")

    ticket_event = TicketEvent(ticket_id=ticket_id, **payload.model_dump())
    session.add(ticket_event)
    await session.commit()
    await session.refresh(ticket_event)
    return EventResponse.model_validate(ticket_event)


@router.get(
    "/{ticket_id}/events",
    response_model=list[EventResponse],
    dependencies=[Depends(APIKeyAuth())],
)
async def list_ticket_events(
    ticket_id: UUID,
    session: AsyncSession = Depends(get_db_session),
) -> list[EventResponse]:
    ticket = await session.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found.")

    query = (
        select(TicketEvent)
        .where(TicketEvent.ticket_id == ticket_id)
        .order_by(TicketEvent.created_at.asc())
    )
    events = (await session.scalars(query)).all()
    return [EventResponse.model_validate(event) for event in events]
