from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.session import get_session_factory
from app.models.knowledge import KnowledgeArticle
from app.models.ticket import Ticket
from app.services.ai_kb_drafter import draft_kb_article
from app.services.ai_logger import log_ai_decision
from app.services.ai_summarizer import generate_resolution_summary
from app.services.audit import record_event
from app.services.ticket_intake import get_ticket_events_payload


logger = logging.getLogger(__name__)


def schedule_resolution_artifacts(ticket_id: UUID) -> asyncio.Task[None] | None:
    settings = get_settings()
    if not settings.openai_api_key:
        return None
    return asyncio.create_task(_generate_resolution_artifacts(ticket_id=ticket_id))


async def _generate_resolution_artifacts(ticket_id: UUID) -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            ticket = await session.get(Ticket, ticket_id)
            if ticket is None:
                return

            events = await get_ticket_events_payload(session=session, ticket_id=ticket_id)
            summary = await _generate_and_log_summary(session=session, ticket=ticket, events=events)
            if summary:
                ticket.resolution_summary = summary

            if ticket.category:
                await _generate_and_store_kb_draft(session=session, ticket=ticket, resolution_summary=summary or "")

            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception(
                "ticket.resolution_artifacts.failed",
                extra={"hub_module": "gateway", "action": "resolution_artifacts"},
            )


async def _generate_and_log_summary(
    *,
    session: AsyncSession,
    ticket: Ticket,
    events: list[dict[str, Any]],
) -> str:
    settings = get_settings()
    input_text = (
        f"title: {ticket.title}\n"
        f"description: {ticket.description}\n"
        f"events: {events}\n"
    )
    try:
        summary = await generate_resolution_summary(
            title=ticket.title,
            description=ticket.description,
            events=events,
            model_name=settings.ai_model_name,
        )
        await log_ai_decision(
            session=session,
            ticket_id=ticket.id,
            decision_type="summary",
            model_name=settings.ai_model_name,
            prompt_version="v1",
            input_text=input_text,
            output_json={"summary": summary},
            confidence=1.0,
            accepted=True,
        )
        await record_event(
            session=session,
            ticket_id=ticket.id,
            event_type="ticket.resolution_summary_generated",
            message="AI resolution summary generated.",
            correlation_id=ticket.correlation_id,
            payload={"summary": summary},
        )
        return summary
    except Exception as exc:
        await log_ai_decision(
            session=session,
            ticket_id=ticket.id,
            decision_type="summary",
            model_name=settings.ai_model_name,
            prompt_version="v1",
            input_text=input_text,
            output_json={"error": str(exc)},
            confidence=0.0,
            accepted=False,
        )
        return ""


async def _generate_and_store_kb_draft(
    *,
    session: AsyncSession,
    ticket: Ticket,
    resolution_summary: str,
) -> None:
    settings = get_settings()
    input_text = (
        f"title: {ticket.title}\n"
        f"description: {ticket.description}\n"
        f"resolution_summary: {resolution_summary}\n"
        f"category: {ticket.category}\n"
    )
    try:
        kb_draft = await draft_kb_article(
            title=ticket.title,
            description=ticket.description,
            resolution_summary=resolution_summary,
            category=ticket.category or "general_inquiry",
            model_name=settings.ai_model_name,
        )
        session.add(
            KnowledgeArticle(
                title=kb_draft.article_title,
                summary=kb_draft.summary,
                body=kb_draft.body,
                category=kb_draft.category,
                source_ticket_id=ticket.id,
                draft_status="draft",
                created_by="ai",
            )
        )
        await log_ai_decision(
            session=session,
            ticket_id=ticket.id,
            decision_type="kb_draft",
            model_name=settings.ai_model_name,
            prompt_version="v1",
            input_text=input_text,
            output_json=kb_draft.model_dump(mode="json"),
            confidence=1.0,
            accepted=True,
        )
        await record_event(
            session=session,
            ticket_id=ticket.id,
            event_type="ticket.kb_draft_created",
            message="AI knowledge base draft created.",
            correlation_id=ticket.correlation_id,
            payload={"title": kb_draft.article_title, "category": kb_draft.category},
        )
    except Exception as exc:
        await log_ai_decision(
            session=session,
            ticket_id=ticket.id,
            decision_type="kb_draft",
            model_name=settings.ai_model_name,
            prompt_version="v1",
            input_text=input_text,
            output_json={"error": str(exc)},
            confidence=0.0,
            accepted=False,
        )
