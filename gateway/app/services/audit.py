from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import EventVisibility, TicketEvent


async def record_event(
    session: AsyncSession,
    ticket_id: UUID,
    event_type: str,
    message: str,
    actor_type: str = "system",
    actor_id: str = "gateway",
    correlation_id: str | None = None,
    causation_id: str | None = None,
    payload: dict | None = None,
    visibility: str = "internal",
) -> TicketEvent:
    if correlation_id is None:
        raise ValueError("correlation_id is required for audit events.")

    ticket_event = TicketEvent(
        ticket_id=ticket_id,
        event_type=event_type,
        actor_type=actor_type,
        actor_id=actor_id,
        correlation_id=correlation_id,
        causation_id=causation_id,
        message=message,
        payload_json=payload,
        visibility=EventVisibility(visibility),
    )
    session.add(ticket_event)
    await session.flush()
    return ticket_event
