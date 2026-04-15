from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import RuntimeConfig, get_settings
from app.models.ticket import ClassificationSource, Ticket, TicketStatus
from app.schemas.ticket import TicketIntakeRequest
from app.services.ai_classifier import ai_classify_ticket
from app.services.ai_logger import log_ai_decision
from app.services.audit import record_event
from app.services.classifier import ClassificationResult, classify_ticket
from app.services.n8n_dispatcher import create_workflow_run
from app.services.router import route_ticket
from app.services.sla import materialize_sla_deadline


logger = logging.getLogger(__name__)


async def create_ticket_record(
    *,
    payload: TicketIntakeRequest,
    session: AsyncSession,
    runtime_config: RuntimeConfig,
) -> Ticket:
    duplicate_query = select(Ticket).where(
        Ticket.idempotency_key == payload.idempotency_key,
        Ticket.source_system == payload.source_system,
    )
    existing_ticket = await session.scalar(duplicate_query)
    if existing_ticket is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate ticket submission for source system and idempotency key.",
        )

    ticket = Ticket(
        source_system=payload.source_system,
        source_record_id=payload.source_record_id,
        idempotency_key=payload.idempotency_key,
        correlation_id=payload.correlation_id,
        requester_name=payload.requester_name,
        requester_email=payload.requester_email,
        requester_department=payload.requester_department,
        title=payload.title,
        description=payload.description,
        requested_service=payload.requested_service,
        priority=payload.priority_hint,
        status=TicketStatus.NEW,
    )
    session.add(ticket)
    await session.flush()

    await record_event(
        session=session,
        ticket_id=ticket.id,
        event_type="ticket.created",
        message="Ticket created.",
        correlation_id=ticket.correlation_id,
        payload={
            "status": ticket.status.value,
            "source_system": ticket.source_system,
            "source_record_id": ticket.source_record_id,
        },
    )

    classification_context = await classify_ticket_with_fallback(session=session, ticket=ticket)
    await record_event(
        session=session,
        ticket_id=ticket.id,
        event_type="ticket.classified",
        message=classification_context["message"],
        correlation_id=ticket.correlation_id,
        payload=classification_context["payload"],
    )

    routing = route_ticket(
        category=ticket.category,
        requester_department=ticket.requester_department,
        routing_rules=runtime_config.routing_rules,
    )
    ticket.assigned_team = routing.assigned_team
    ticket.assigned_module = routing.assigned_module
    ticket.routing_policy_version = routing.routing_policy_version

    await record_event(
        session=session,
        ticket_id=ticket.id,
        event_type="ticket.routed",
        message="Ticket routed using rule-based policy.",
        correlation_id=ticket.correlation_id,
        payload={
            "assigned_team": ticket.assigned_team,
            "assigned_module": ticket.assigned_module,
            "routing_policy_version": ticket.routing_policy_version,
        },
    )

    await transition_ticket_status(
        session=session,
        ticket=ticket,
        new_status=TicketStatus.TRIAGED,
        correlation_id=ticket.correlation_id,
    )
    await transition_ticket_status(
        session=session,
        ticket=ticket,
        new_status=TicketStatus.ROUTED,
        correlation_id=ticket.correlation_id,
    )

    sla_deadline = await materialize_sla_deadline(
        session=session,
        ticket_id=ticket.id,
        priority=ticket.priority or "P3",
        created_at=ticket.created_at,
        sla_config=runtime_config.sla_config,
    )
    ticket.response_due_at = sla_deadline.response_due_at
    ticket.resolution_due_at = sla_deadline.resolution_due_at

    await record_event(
        session=session,
        ticket_id=ticket.id,
        event_type="ticket.sla_set",
        message="Ticket SLA deadlines materialized.",
        correlation_id=ticket.correlation_id,
        payload={
            "policy_version": sla_deadline.policy_version,
            "response_due_at": sla_deadline.response_due_at.isoformat(),
            "resolution_due_at": sla_deadline.resolution_due_at.isoformat(),
        },
    )

    workflow_run = await create_workflow_run(
        session=session,
        ticket_id=ticket.id,
        correlation_id=ticket.correlation_id,
    )
    setattr(ticket, "_workflow_run_id", workflow_run.id)
    await record_event(
        session=session,
        ticket_id=ticket.id,
        event_type="ticket.workflow_dispatched",
        message="Workflow dispatch recorded for n8n.",
        correlation_id=ticket.correlation_id,
        payload={
            "workflow_run_id": str(workflow_run.id),
            "workflow_name": workflow_run.workflow_name,
            "status": workflow_run.status,
            "attempt": workflow_run.attempt,
        },
    )

    return ticket


async def classify_ticket_with_fallback(
    *,
    session: AsyncSession,
    ticket: Ticket,
) -> dict[str, Any]:
    settings = get_settings()
    ai_attempted = False
    ai_confidence = 0.0
    fallback_reason: str | None = None

    if settings.openai_api_key:
        ai_attempted = True
        prompt_version = "v1"
        input_text = _build_classification_input(ticket)
        try:
            ai_result = await ai_classify_ticket(
                title=ticket.title,
                description=ticket.description,
                requested_service=ticket.requested_service,
                requester_department=ticket.requester_department,
                model_name=settings.ai_model_name,
                prompt_version=prompt_version,
            )
            ai_confidence = ai_result.confidence
            accepted = ai_result.confidence >= settings.ai_confidence_threshold and ai_result.category is not None
            await log_ai_decision(
                session=session,
                ticket_id=ticket.id,
                decision_type="classification",
                model_name=ai_result.model_name,
                prompt_version=ai_result.prompt_version,
                input_text=input_text,
                output_json=ai_result.model_dump(mode="json"),
                confidence=ai_result.confidence,
                accepted=accepted,
            )
            if accepted:
                ticket.category = ai_result.category
                ticket.subcategory = ai_result.subcategory
                ticket.priority = ai_result.priority
                ticket.severity_reason = ai_result.reasoning
                ticket.classification_source = ClassificationSource.AI
                return {
                    "message": "Ticket classified by AI classifier.",
                    "payload": {
                        "category": ticket.category,
                        "subcategory": ticket.subcategory,
                        "priority": ticket.priority,
                        "classification_source": ticket.classification_source.value,
                        "confidence": ai_result.confidence,
                        "prompt_version": ai_result.prompt_version,
                        "model_name": ai_result.model_name,
                    },
                }
            fallback_reason = "low_confidence"
        except Exception as exc:  # pragma: no cover - covered via route-level behavior tests.
            logger.exception(
                "ticket.ai_classification.failed",
                extra={"hub_module": "gateway", "action": "ticket_ai_classification"},
            )
            fallback_reason = "error"
            await log_ai_decision(
                session=session,
                ticket_id=ticket.id,
                decision_type="classification",
                model_name=settings.ai_model_name,
                prompt_version=prompt_version,
                input_text=input_text,
                output_json={"error": str(exc)},
                confidence=0.0,
                accepted=False,
            )

    rule_result = classify_ticket(
        title=ticket.title,
        description=ticket.description,
        requested_service=ticket.requested_service,
        requester_department=ticket.requester_department,
    )
    _apply_rule_classification(ticket=ticket, result=rule_result)

    payload: dict[str, Any] = {
        "category": ticket.category,
        "subcategory": ticket.subcategory,
        "priority": ticket.priority,
        "classification_source": ticket.classification_source.value,
    }
    if ai_attempted:
        payload["ai_confidence"] = ai_confidence
    if fallback_reason:
        payload["fallback_reason"] = fallback_reason

    return {
        "message": "Ticket classified by rule-based classifier.",
        "payload": payload,
    }


async def transition_ticket_status(
    *,
    session: AsyncSession,
    ticket: Ticket,
    new_status: TicketStatus,
    correlation_id: str,
    message: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    previous_status = ticket.status
    ticket.status = new_status
    event_payload = {
        "from_status": previous_status.value,
        "to_status": new_status.value,
    }
    if payload:
        event_payload.update(payload)

    await record_event(
        session=session,
        ticket_id=ticket.id,
        event_type="ticket.status_changed",
        message=message or f"Ticket status changed to {new_status.value}.",
        correlation_id=correlation_id,
        payload=event_payload,
    )


def _apply_rule_classification(*, ticket: Ticket, result: ClassificationResult) -> None:
    ticket.category = result.category
    ticket.subcategory = result.subcategory
    ticket.priority = result.priority
    ticket.classification_source = ClassificationSource(result.classification_source)
    ticket.severity_reason = None


def _build_classification_input(ticket: Ticket) -> str:
    return (
        f"requester_name: {ticket.requester_name}\n"
        f"requester_email: {ticket.requester_email}\n"
        f"requester_department: {ticket.requester_department}\n"
        f"title: {ticket.title}\n"
        f"description: {ticket.description}\n"
        f"requested_service: {ticket.requested_service}\n"
    )


def should_schedule_servicenow_outbound(ticket: Ticket) -> bool:
    settings = get_settings()
    return bool(
        settings.servicenow_sync_enabled
        and settings.servicenow_instance_url
        and settings.servicenow_username
        and settings.servicenow_password
        and ticket.source_system != "servicenow"
    )


async def get_existing_ticket_by_idempotency(
    *,
    session: AsyncSession,
    source_system: str,
    idempotency_key: str,
) -> Ticket | None:
    return await session.scalar(
        select(Ticket).where(
            Ticket.source_system == source_system,
            Ticket.idempotency_key == idempotency_key,
        )
    )


async def get_ticket_events_payload(
    *,
    session: AsyncSession,
    ticket_id: UUID,
) -> list[dict[str, Any]]:
    from app.models.event import TicketEvent

    query = select(TicketEvent).where(TicketEvent.ticket_id == ticket_id).order_by(TicketEvent.created_at.asc())
    events = (await session.scalars(query)).all()
    return [
        {
            "event_type": event.event_type,
            "message": event.message,
            "payload_json": event.payload_json,
            "created_at": event.created_at.isoformat(),
        }
        for event in events
    ]
