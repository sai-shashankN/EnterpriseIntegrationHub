from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Enum as SqlEnum, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TicketStatus(str, Enum):
    NEW = "new"
    TRIAGED = "triaged"
    ROUTED = "routed"
    IN_PROGRESS = "in_progress"
    WAITING_ON_EXTERNAL = "waiting_on_external"
    ESCALATED = "escalated"
    MANUAL_REVIEW = "manual_review"
    RESOLVED = "resolved"
    CLOSED = "closed"
    FAILED = "failed"


class ClassificationSource(str, Enum):
    RULE = "rule"
    AI = "ai"
    MANUAL = "manual"


class Ticket(Base):
    __tablename__ = "ticket"
    __table_args__ = (
        UniqueConstraint(
            "idempotency_key",
            "source_system",
            name="uq_ticket_idempotency_source_system",
        ),
        Index("ix_ticket_correlation_id", "correlation_id"),
        Index("ix_ticket_status", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    tenant_key: Mapped[str] = mapped_column(String(100), default="demo", nullable=False)
    source_system: Mapped[str] = mapped_column(String(100), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(255), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(255), nullable=False)
    requester_name: Mapped[str] = mapped_column(String(255), nullable=False)
    requester_email: Mapped[str] = mapped_column(String(255), nullable=False)
    requester_employee_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    requester_department: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    requested_service: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str | None] = mapped_column(String(255), nullable=True)
    subcategory: Mapped[str | None] = mapped_column(String(255), nullable=True)
    priority: Mapped[str | None] = mapped_column(String(50), nullable=True)
    classification_source: Mapped[ClassificationSource | None] = mapped_column(
        SqlEnum(ClassificationSource, name="classification_source", values_callable=lambda e: [x.value for x in e]),
        nullable=True,
    )
    severity_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_team: Mapped[str | None] = mapped_column(String(255), nullable=True)
    assigned_module: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[TicketStatus] = mapped_column(
        SqlEnum(TicketStatus, name="ticket_status", values_callable=lambda e: [x.value for x in e]),
        default=TicketStatus.NEW,
        nullable=False,
    )
    manual_override: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    routing_policy_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    resolution_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    resolution_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    response_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )
