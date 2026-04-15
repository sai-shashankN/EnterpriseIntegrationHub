from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.models.ticket import Ticket
from app.services.sla import compute_sla_deadline, materialize_sla_deadline


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("priority", "response_minutes", "resolution_minutes"),
    [
        ("P1", 15, 120),
        ("P2", 60, 480),
        ("P3", 240, 1440),
        ("P4", 1440, 4320),
    ],
)
async def test_compute_sla_deadline_for_each_priority(
    runtime_config,
    priority: str,
    response_minutes: int,
    resolution_minutes: int,
) -> None:
    created_at = datetime(2026, 4, 6, 12, 0, tzinfo=UTC)

    result = compute_sla_deadline(
        priority=priority,
        created_at=created_at,
        sla_config=runtime_config.sla_config,
    )

    assert result.response_due_at == created_at + timedelta(minutes=response_minutes)
    assert result.resolution_due_at == created_at + timedelta(minutes=resolution_minutes)
    assert result.policy_version == runtime_config.sla_config.version


@pytest.mark.anyio
async def test_materialize_sla_deadline_persists_policy_version(
    db_session,
    runtime_config,
) -> None:
    ticket = Ticket(
        source_system="api",
        source_record_id="SRC-1",
        idempotency_key="idem-1",
        correlation_id="corr-1",
        requester_name="Test User",
        requester_email="test@example.com",
        requester_department="IT",
        title="Server down",
        description="Production down",
        requested_service="ops",
    )
    db_session.add(ticket)
    await db_session.commit()

    deadline = await materialize_sla_deadline(
        session=db_session,
        ticket_id=ticket.id,
        priority="P1",
        created_at=ticket.created_at,
        sla_config=runtime_config.sla_config,
    )
    await db_session.commit()

    assert deadline.ticket_id == ticket.id
    assert deadline.policy_version == runtime_config.sla_config.version
    assert deadline.response_due_at.tzinfo is not None
    assert deadline.resolution_due_at.tzinfo is not None
