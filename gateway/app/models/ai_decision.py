from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Enum as SqlEnum, Float, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DecisionType(str, Enum):
    CLASSIFICATION = "classification"
    ROUTING_ASSIST = "routing_assist"
    SUMMARY = "summary"
    KB_DRAFT = "kb_draft"


class AIDecision(Base):
    __tablename__ = "ai_decision"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    ticket_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("ticket.id", ondelete="CASCADE"), nullable=False)
    decision_type: Mapped[DecisionType] = mapped_column(
        SqlEnum(DecisionType, name="decision_type", values_callable=lambda e: [x.value for x in e]),
        nullable=False,
    )
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(100), nullable=False)
    input_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    redacted_input: Mapped[str] = mapped_column(Text, nullable=False)
    output_json: Mapped[dict | list] = mapped_column(JSON, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    accepted: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
