from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import RuntimeConfig, get_settings
from app.db.session import get_session_factory
from app.models.sla import SLADeadline
from app.models.ticket import Ticket, TicketStatus
from app.services.audit import record_event
from app.services.notifications import notify_sla_breach, notify_ticket_escalated


OPEN_TICKET_STATUSES = (
    TicketStatus.NEW,
    TicketStatus.TRIAGED,
    TicketStatus.ROUTED,
    TicketStatus.IN_PROGRESS,
    TicketStatus.WAITING_ON_EXTERNAL,
    TicketStatus.ESCALATED,
    TicketStatus.MANUAL_REVIEW,
)


@dataclass(slots=True)
class SLABreachRecord:
    ticket: Ticket
    deadline: SLADeadline
    breach_types: list[str]


async def check_sla_breaches() -> list[dict[str, Any]]:
    settings = get_settings()
    runtime_config = settings.load_runtime_config()
    session_factory = get_session_factory()

    async with session_factory() as session:
        async with session.begin():
            breaches = await _collect_sla_breaches(
                session=session,
                now=datetime.now(UTC),
            )
            serialized: list[dict[str, Any]] = []
            for breach in breaches:
                await _apply_breach_updates(
                    session=session,
                    breach=breach,
                    runtime_config=runtime_config,
                )
                serialized.append(_serialize_breach(breach.ticket, breach.deadline, breach.breach_types))
        return serialized


async def list_active_escalations(session: AsyncSession) -> list[dict[str, Any]]:
    query = (
        select(Ticket, SLADeadline)
        .join(SLADeadline, SLADeadline.ticket_id == Ticket.id)
        .where(
            Ticket.status.in_((TicketStatus.ESCALATED, TicketStatus.MANUAL_REVIEW)),
            or_(
                SLADeadline.response_breached_at.is_not(None),
                SLADeadline.resolution_breached_at.is_not(None),
            ),
        )
        .order_by(Ticket.updated_at.desc())
    )
    rows = (await session.execute(query)).all()
    return [
        _serialize_breach(
            ticket,
            deadline,
            _breach_types_from_deadline(ticket=ticket, deadline=deadline, now=datetime.now(UTC)),
        )
        for ticket, deadline in rows
    ]


async def _collect_sla_breaches(
    *,
    session: AsyncSession,
    now: datetime,
) -> list[SLABreachRecord]:
    query = (
        select(Ticket, SLADeadline)
        .join(SLADeadline, SLADeadline.ticket_id == Ticket.id)
        .where(
            Ticket.status.in_(OPEN_TICKET_STATUSES),
            or_(
                and_(
                    Ticket.first_response_at.is_(None),
                    Ticket.response_due_at.is_not(None),
                    Ticket.response_due_at < now,
                    SLADeadline.response_breached_at.is_(None),
                ),
                and_(
                    Ticket.resolved_at.is_(None),
                    Ticket.resolution_due_at.is_not(None),
                    Ticket.resolution_due_at < now,
                    SLADeadline.resolution_breached_at.is_(None),
                ),
            ),
        )
        .order_by(Ticket.created_at.asc())
    )
    rows = (await session.execute(query)).all()
    return [
        SLABreachRecord(
            ticket=ticket,
            deadline=deadline,
            breach_types=_breach_types_from_deadline(ticket=ticket, deadline=deadline, now=now),
        )
        for ticket, deadline in rows
    ]


async def _apply_breach_updates(
    *,
    session: AsyncSession,
    breach: SLABreachRecord,
    runtime_config: RuntimeConfig,
) -> None:
    now = datetime.now(UTC)
    ticket = breach.ticket
    deadline = breach.deadline

    if "response" in breach.breach_types and deadline.response_breached_at is None:
        deadline.response_breached_at = now
    if "resolution" in breach.breach_types and deadline.resolution_breached_at is None:
        deadline.resolution_breached_at = now

    deadline.escalation_level += 1
    deadline.last_evaluated_at = now

    if ticket.status not in {TicketStatus.MANUAL_REVIEW, TicketStatus.ESCALATED}:
        ticket.status = _target_escalation_status(breach.breach_types)

    await record_event(
        session=session,
        ticket_id=ticket.id,
        event_type="ticket.escalated",
        message=f"Ticket escalated due to {', '.join(breach.breach_types)} SLA breach.",
        correlation_id=ticket.correlation_id,
        payload={
            "breach_types": breach.breach_types,
            "status": ticket.status.value,
            "escalation_level": deadline.escalation_level,
            "response_breached_at": deadline.response_breached_at.isoformat() if deadline.response_breached_at else None,
            "resolution_breached_at": deadline.resolution_breached_at.isoformat() if deadline.resolution_breached_at else None,
        },
    )

    policy = runtime_config.sla_config.policies.get(ticket.priority or "P3") or runtime_config.sla_config.policies["P3"]
    await notify_ticket_escalated(
        ticket=ticket,
        escalation_target=policy.escalation_target,
        breach_types=breach.breach_types,
        escalation_level=deadline.escalation_level,
    )
    await notify_sla_breach(
        ticket=ticket,
        runtime_config=runtime_config,
        breach_types=breach.breach_types,
        escalation_level=deadline.escalation_level,
    )


def _target_escalation_status(breach_types: list[str]) -> TicketStatus:
    if "resolution" in breach_types:
        return TicketStatus.MANUAL_REVIEW
    return TicketStatus.ESCALATED


def _breach_types_from_deadline(
    *,
    ticket: Ticket,
    deadline: SLADeadline,
    now: datetime,
) -> list[str]:
    response_due_at = _ensure_utc(deadline.response_due_at)
    resolution_due_at = _ensure_utc(deadline.resolution_due_at)
    breach_types: list[str] = []
    if (
        ticket.first_response_at is None
        and deadline.response_breached_at is None
        and response_due_at < now
    ):
        breach_types.append("response")
    if (
        ticket.resolved_at is None
        and deadline.resolution_breached_at is None
        and resolution_due_at < now
    ):
        breach_types.append("resolution")
    if not breach_types:
        if deadline.response_breached_at is not None:
            breach_types.append("response")
        if deadline.resolution_breached_at is not None:
            breach_types.append("resolution")
    return breach_types


def _serialize_breach(ticket: Ticket, deadline: SLADeadline, breach_types: list[str]) -> dict[str, Any]:
    return {
        "ticket_id": str(ticket.id),
        "title": ticket.title,
        "priority": ticket.priority,
        "status": ticket.status.value,
        "assigned_team": ticket.assigned_team,
        "assigned_module": ticket.assigned_module,
        "escalation_level": deadline.escalation_level,
        "breach_types": breach_types,
        "response_due_at": _ensure_utc(deadline.response_due_at).isoformat(),
        "resolution_due_at": _ensure_utc(deadline.resolution_due_at).isoformat(),
        "response_breached_at": _ensure_utc(deadline.response_breached_at).isoformat() if deadline.response_breached_at else None,
        "resolution_breached_at": _ensure_utc(deadline.resolution_breached_at).isoformat() if deadline.resolution_breached_at else None,
        "last_evaluated_at": _ensure_utc(deadline.last_evaluated_at).isoformat(),
    }


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
