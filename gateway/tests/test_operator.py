from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.event import TicketEvent
from app.models.sla import SLADeadline
from app.models.ticket import ClassificationSource, Ticket, TicketStatus


async def _create_operator_ticket(
    db_session,
    *,
    correlation_id: str,
    status: TicketStatus,
    resolution_code: str | None = None,
) -> Ticket:
    created_at = datetime.now(UTC) - timedelta(hours=2)
    ticket = Ticket(
        source_system="api",
        source_record_id=f"SRC-{correlation_id}",
        idempotency_key=f"idem-{correlation_id}",
        correlation_id=correlation_id,
        requester_name="Synthetic Operator User",
        requester_email="synthetic.operator@example.test",
        requester_department="IT",
        title=f"Synthetic Operator Ticket {correlation_id}",
        description="Synthetic operator action ticket.",
        requested_service="ops",
        category="server_issue",
        priority="P1",
        classification_source=ClassificationSource.RULE,
        assigned_team="ops_it",
        assigned_module="ops",
        status=status,
        resolution_code=resolution_code,
        created_at=created_at,
        updated_at=created_at,
    )
    db_session.add(ticket)
    await db_session.flush()
    return ticket


@pytest.mark.anyio
async def test_approve_moves_ticket_from_manual_review(
    test_client,
    auth_headers,
    db_session,
) -> None:
    ticket = await _create_operator_ticket(
        db_session,
        correlation_id="operator-approve",
        status=TicketStatus.MANUAL_REVIEW,
        resolution_code="validated_fix",
    )
    ticket_id = ticket.id
    await db_session.commit()

    response = await test_client.post(
        f"/api/v1/operator/tickets/{ticket_id}/approve",
        headers=auth_headers,
        json={"decision": "approve", "notes": "Synthetic approval"},
    )

    db_session.expire_all()
    refreshed = await db_session.get(Ticket, ticket_id)

    assert response.status_code == 200
    assert refreshed is not None
    assert refreshed.status == TicketStatus.RESOLVED


@pytest.mark.anyio
async def test_reject_records_event(
    test_client,
    auth_headers,
    db_session,
) -> None:
    ticket = await _create_operator_ticket(
        db_session,
        correlation_id="operator-reject",
        status=TicketStatus.MANUAL_REVIEW,
    )
    ticket_id = ticket.id
    await db_session.commit()

    response = await test_client.post(
        f"/api/v1/operator/tickets/{ticket_id}/approve",
        headers=auth_headers,
        json={"decision": "reject", "notes": "Synthetic rejection"},
    )

    db_session.expire_all()
    events = (
        await db_session.scalars(
            select(TicketEvent).where(TicketEvent.ticket_id == ticket_id).order_by(TicketEvent.created_at.asc())
        )
    ).all()
    refreshed = await db_session.get(Ticket, ticket_id)

    assert response.status_code == 200
    assert refreshed is not None
    assert refreshed.status == TicketStatus.IN_PROGRESS
    assert events[-1].event_type == "ticket.operator_decision"


@pytest.mark.anyio
async def test_reassign_updates_team_and_module(
    test_client,
    auth_headers,
    db_session,
) -> None:
    ticket = await _create_operator_ticket(
        db_session,
        correlation_id="operator-reassign",
        status=TicketStatus.IN_PROGRESS,
    )
    ticket_id = ticket.id
    await db_session.commit()

    response = await test_client.post(
        f"/api/v1/operator/tickets/{ticket_id}/reassign",
        headers=auth_headers,
        json={
            "assigned_team": "finance_it",
            "assigned_module": "finance",
            "reason": "Synthetic reassignment",
        },
    )

    db_session.expire_all()
    refreshed = await db_session.get(Ticket, ticket_id)

    assert response.status_code == 200
    assert refreshed is not None
    assert refreshed.assigned_team == "finance_it"
    assert refreshed.assigned_module == "finance"
    assert refreshed.manual_override is True


@pytest.mark.anyio
async def test_escalations_listing(
    test_client,
    auth_headers,
    db_session,
) -> None:
    ticket = await _create_operator_ticket(
        db_session,
        correlation_id="operator-escalation",
        status=TicketStatus.ESCALATED,
    )
    ticket_id = ticket.id
    db_session.add(
        SLADeadline(
            ticket_id=ticket_id,
            policy_version="1.0",
            response_due_at=datetime.now(UTC) - timedelta(hours=2),
            resolution_due_at=datetime.now(UTC) + timedelta(hours=2),
            response_breached_at=datetime.now(UTC) - timedelta(hours=1),
            resolution_breached_at=None,
            escalation_level=2,
            last_evaluated_at=datetime.now(UTC),
        )
    )
    await db_session.commit()

    response = await test_client.get(
        "/api/v1/operator/escalations",
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.json()[0]["ticket_id"] == str(ticket_id)
    assert response.json()[0]["status"] == "escalated"
