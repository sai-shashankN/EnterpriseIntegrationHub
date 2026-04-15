from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.event import TicketEvent
from app.models.sla import SLADeadline
from app.models.ticket import ClassificationSource, Ticket, TicketStatus
from app.services.sla_monitor import check_sla_breaches


async def _create_ticket_with_deadline(
    db_session,
    *,
    correlation_id: str,
    status: TicketStatus,
    response_due_at: datetime,
    resolution_due_at: datetime,
    first_response_at: datetime | None = None,
    resolved_at: datetime | None = None,
    escalation_level: int = 0,
) -> Ticket:
    created_at = response_due_at - timedelta(hours=2)
    ticket = Ticket(
        source_system="api",
        source_record_id=f"SRC-{correlation_id}",
        idempotency_key=f"idem-{correlation_id}",
        correlation_id=correlation_id,
        requester_name="Synthetic User",
        requester_email="synthetic.user@example.test",
        requester_department="IT",
        title=f"Synthetic SLA Ticket {correlation_id}",
        description="Synthetic SLA monitor test ticket.",
        requested_service="ops",
        category="server_issue",
        priority="P1",
        classification_source=ClassificationSource.RULE,
        assigned_team="ops_it",
        assigned_module="ops",
        status=status,
        first_response_at=first_response_at,
        response_due_at=response_due_at,
        resolution_due_at=resolution_due_at,
        resolved_at=resolved_at,
        created_at=created_at,
        updated_at=created_at,
    )
    db_session.add(ticket)
    await db_session.flush()

    db_session.add(
        SLADeadline(
            ticket_id=ticket.id,
            policy_version="1.0",
            response_due_at=response_due_at,
            resolution_due_at=resolution_due_at,
            escalation_level=escalation_level,
            last_evaluated_at=created_at,
        )
    )
    await db_session.commit()
    return ticket


@pytest.mark.anyio
async def test_breach_detection_finds_overdue_tickets(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    response_ticket = await _create_ticket_with_deadline(
        db_session,
        correlation_id="sla-response",
        status=TicketStatus.IN_PROGRESS,
        response_due_at=now - timedelta(minutes=30),
        resolution_due_at=now + timedelta(hours=1),
    )
    resolution_ticket = await _create_ticket_with_deadline(
        db_session,
        correlation_id="sla-resolution",
        status=TicketStatus.IN_PROGRESS,
        response_due_at=now - timedelta(hours=3),
        resolution_due_at=now - timedelta(minutes=10),
        first_response_at=now - timedelta(hours=2, minutes=45),
    )

    async def _noop_notification(**_: object):
        return True

    monkeypatch.setattr("app.services.sla_monitor.notify_ticket_escalated", _noop_notification)
    monkeypatch.setattr("app.services.sla_monitor.notify_sla_breach", _noop_notification)

    result = await check_sla_breaches()

    response_deadline = await db_session.get(SLADeadline, response_ticket.id)
    resolution_deadline = await db_session.get(SLADeadline, resolution_ticket.id)

    assert len(result) == 2
    assert {item["ticket_id"] for item in result} == {str(response_ticket.id), str(resolution_ticket.id)}
    assert response_deadline is not None
    assert response_deadline.response_breached_at is not None
    assert response_deadline.escalation_level == 1
    assert resolution_deadline is not None
    assert resolution_deadline.resolution_breached_at is not None
    assert resolution_deadline.escalation_level == 1


@pytest.mark.anyio
async def test_escalation_level_increments_and_records_event(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    ticket = await _create_ticket_with_deadline(
        db_session,
        correlation_id="sla-increment",
        status=TicketStatus.IN_PROGRESS,
        response_due_at=now - timedelta(minutes=20),
        resolution_due_at=now + timedelta(hours=1),
        escalation_level=2,
    )
    ticket_id = ticket.id

    async def _noop_notification(**_: object):
        return True

    monkeypatch.setattr("app.services.sla_monitor.notify_ticket_escalated", _noop_notification)
    monkeypatch.setattr("app.services.sla_monitor.notify_sla_breach", _noop_notification)

    await check_sla_breaches()

    db_session.expire_all()
    deadline = await db_session.get(SLADeadline, ticket_id)
    events = (
        await db_session.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket_id))
    ).all()
    ticket = await db_session.get(Ticket, ticket_id)

    assert deadline is not None
    assert deadline.escalation_level == 3
    assert ticket is not None
    assert ticket.status == TicketStatus.ESCALATED
    assert events[-1].event_type == "ticket.escalated"


@pytest.mark.anyio
async def test_no_false_positives_on_non_breached_tickets(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    ticket = await _create_ticket_with_deadline(
        db_session,
        correlation_id="sla-clean",
        status=TicketStatus.IN_PROGRESS,
        response_due_at=now + timedelta(minutes=30),
        resolution_due_at=now + timedelta(hours=3),
        first_response_at=now - timedelta(minutes=5),
    )

    async def _noop_notification(**_: object):
        return True

    monkeypatch.setattr("app.services.sla_monitor.notify_ticket_escalated", _noop_notification)
    monkeypatch.setattr("app.services.sla_monitor.notify_sla_breach", _noop_notification)

    result = await check_sla_breaches()

    deadline = await db_session.get(SLADeadline, ticket.id)
    assert result == []
    assert deadline is not None
    assert deadline.response_breached_at is None
    assert deadline.resolution_breached_at is None
    assert deadline.escalation_level == 0
