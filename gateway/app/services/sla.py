from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import SLAConfig
from app.models.sla import SLADeadline


@dataclass(frozen=True, slots=True)
class SLAComputation:
    response_due_at: datetime
    resolution_due_at: datetime
    policy_version: str


async def materialize_sla_deadline(
    *,
    session: AsyncSession,
    ticket_id: UUID,
    priority: str,
    created_at: datetime,
    sla_config: SLAConfig,
) -> SLADeadline:
    computation = compute_sla_deadline(
        priority=priority,
        created_at=created_at,
        sla_config=sla_config,
    )
    deadline = SLADeadline(
        ticket_id=ticket_id,
        policy_version=computation.policy_version,
        response_due_at=computation.response_due_at,
        resolution_due_at=computation.resolution_due_at,
    )
    session.add(deadline)
    await session.flush()
    return deadline


def compute_sla_deadline(
    *,
    priority: str,
    created_at: datetime,
    sla_config: SLAConfig,
) -> SLAComputation:
    normalized_created_at = _ensure_utc(created_at)
    effective_priority = priority if priority in sla_config.policies else "P3"
    policy = sla_config.policies[effective_priority]

    return SLAComputation(
        response_due_at=normalized_created_at + timedelta(minutes=policy.response_minutes),
        resolution_due_at=normalized_created_at + timedelta(minutes=policy.resolution_minutes),
        policy_version=sla_config.version,
    )


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
