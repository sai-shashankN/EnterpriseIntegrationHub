from __future__ import annotations

from uuid import UUID
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.ai_decision import AIDecision
from app.models.event import TicketEvent
from app.models.sla import SLADeadline
from app.models.ticket import Ticket, TicketStatus
from app.models.workflow import WorkflowRun
from app.schemas.ai import AIClassificationResult


def build_ticket_payload(
    *,
    idempotency_key: str,
    source_record_id: str,
    correlation_id: str,
    title: str = "Server down",
    description: str = "urgent production down with 503 responses",
    department: str = "IT",
) -> dict[str, str]:
    return {
        "source_system": "api",
        "source_record_id": source_record_id,
        "idempotency_key": idempotency_key,
        "correlation_id": correlation_id,
        "requester_name": "Test User",
        "requester_email": "test.user@example.com",
        "requester_department": department,
        "title": title,
        "description": description,
        "requested_service": "ops",
    }


@pytest.mark.anyio
async def test_full_ticket_creation_lifecycle(
    test_client,
    auth_headers,
    db_session,
    dispatcher_calls,
) -> None:
    response = await test_client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json=build_ticket_payload(
            idempotency_key="idem-full-1",
            source_record_id="SRC-FULL-1",
            correlation_id="corr-full-1",
        ),
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["category"] == "server_issue"
    assert payload["priority"] == "P1"
    assert payload["classification_source"] == "rule"
    assert payload["assigned_team"] == "ops_it"
    assert payload["assigned_module"] == "ops"
    assert payload["routing_policy_version"] == "1.0"
    assert payload["status"] == "routed"
    assert payload["response_due_at"] is not None
    assert payload["resolution_due_at"] is not None

    ticket_id = UUID(payload["id"])
    events = (
        await db_session.scalars(
            select(TicketEvent)
            .where(TicketEvent.ticket_id == ticket_id)
            .order_by(TicketEvent.created_at.asc())
        )
    ).all()
    event_types = [event.event_type for event in events]
    assert event_types == [
        "ticket.created",
        "ticket.classified",
        "ticket.routed",
        "ticket.status_changed",
        "ticket.status_changed",
        "ticket.sla_set",
        "ticket.workflow_dispatched",
    ]

    workflow_runs = (
        await db_session.scalars(select(WorkflowRun).where(WorkflowRun.ticket_id == ticket_id))
    ).all()
    assert len(workflow_runs) == 1
    assert workflow_runs[0].status == "dispatched"
    assert workflow_runs[0].attempt == 1

    sla_deadline = await db_session.get(SLADeadline, ticket_id)
    assert sla_deadline is not None
    assert sla_deadline.policy_version == "1.0"
    assert dispatcher_calls
    assert dispatcher_calls[0]["category"] == "server_issue"
    assert dispatcher_calls[0]["assigned_module"] == "ops"


@pytest.mark.anyio
async def test_duplicate_submission_is_rejected(
    test_client,
    auth_headers,
    dispatcher_calls,
) -> None:
    payload = build_ticket_payload(
        idempotency_key="idem-dup-1",
        source_record_id="SRC-DUP-1",
        correlation_id="corr-dup-1",
    )

    first_response = await test_client.post("/api/v1/tickets", headers=auth_headers, json=payload)
    second_response = await test_client.post("/api/v1/tickets", headers=auth_headers, json=payload)

    assert first_response.status_code == 201
    assert second_response.status_code == 409
    assert dispatcher_calls


@pytest.mark.anyio
async def test_get_ticket_by_id_returns_200_and_404(
    test_client,
    auth_headers,
    dispatcher_calls,
) -> None:
    create_response = await test_client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json=build_ticket_payload(
            idempotency_key="idem-get-1",
            source_record_id="SRC-GET-1",
            correlation_id="corr-get-1",
        ),
    )
    ticket_id = UUID(create_response.json()["id"])

    found_response = await test_client.get(f"/api/v1/tickets/{ticket_id}", headers=auth_headers)
    missing_response = await test_client.get(
        f"/api/v1/tickets/{uuid4()}",
        headers=auth_headers,
    )

    assert found_response.status_code == 200
    assert found_response.json()["id"] == str(ticket_id)
    assert missing_response.status_code == 404
    assert dispatcher_calls


@pytest.mark.anyio
async def test_list_tickets_with_filters(
    test_client,
    auth_headers,
    dispatcher_calls,
) -> None:
    await test_client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json=build_ticket_payload(
            idempotency_key="idem-list-1",
            source_record_id="SRC-LIST-1",
            correlation_id="corr-list-1",
            title="Server down",
            description="urgent production down with 500 responses",
        ),
    )
    await test_client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json=build_ticket_payload(
            idempotency_key="idem-list-2",
            source_record_id="SRC-LIST-2",
            correlation_id="corr-list-2",
            title="Need payroll help",
            description="Question about salary and benefits",
            department="HR",
        ),
    )

    response = await test_client.get(
        "/api/v1/tickets",
        headers=auth_headers,
        params={"assigned_team": "ops_it", "priority": "P1"},
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["assigned_team"] == "ops_it"
    assert response.json()[0]["priority"] == "P1"
    assert dispatcher_calls


@pytest.mark.anyio
async def test_workflow_callback_updates_workflow_run_and_records_event(
    test_client,
    auth_headers,
    db_session,
    dispatcher_calls,
) -> None:
    create_response = await test_client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json=build_ticket_payload(
            idempotency_key="idem-callback-1",
            source_record_id="SRC-CALLBACK-1",
            correlation_id="corr-callback-1",
        ),
    )
    ticket_id = UUID(create_response.json()["id"])
    workflow_run = (
        await db_session.scalars(select(WorkflowRun).where(WorkflowRun.ticket_id == ticket_id))
    ).one()

    callback_response = await test_client.post(
        f"/api/v1/workflows/{workflow_run.id}/callback",
        headers=auth_headers,
        json={"status": "completed", "error_code": None, "error_message": None},
    )

    await db_session.refresh(workflow_run)
    callback_events = (
        await db_session.scalars(
            select(TicketEvent)
            .where(TicketEvent.ticket_id == ticket_id)
            .order_by(TicketEvent.created_at.asc())
        )
    ).all()

    assert callback_response.status_code == 200
    assert workflow_run.status == "completed"
    assert workflow_run.finished_at is not None
    assert workflow_run.duration_ms is not None
    assert callback_events[-1].event_type == "ticket.workflow_completed"
    assert dispatcher_calls


@pytest.mark.anyio
async def test_ticket_creation_uses_ai_classification_when_confident(
    test_client,
    auth_headers,
    db_session,
    dispatcher_calls,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    async def _fake_ai_classify_ticket(**_: object) -> AIClassificationResult:
        return AIClassificationResult(
            category="general_inquiry",
            subcategory="vpn",
            priority="P2",
            confidence=0.92,
            reasoning="The request is informational and urgent enough for P2.",
            model_name="claude-sonnet-4-20250514",
            prompt_version="v1",
        )

    import app.services.ticket_intake as ticket_intake_service

    monkeypatch.setattr(ticket_intake_service, "ai_classify_ticket", _fake_ai_classify_ticket)

    response = await test_client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json=build_ticket_payload(
            idempotency_key="idem-ai-route-1",
            source_record_id="SRC-AI-ROUTE-1",
            correlation_id="corr-ai-route-1",
            title="VPN request",
            description="Need help understanding the VPN setup for travel.",
        ),
    )

    ai_decisions = (await db_session.scalars(select(AIDecision))).all()

    assert response.status_code == 201
    assert response.json()["classification_source"] == "ai"
    assert response.json()["category"] == "general_inquiry"
    assert response.json()["priority"] == "P2"
    assert len(ai_decisions) == 1
    assert ai_decisions[0].accepted is True
    assert dispatcher_calls


@pytest.mark.anyio
async def test_ticket_creation_falls_back_when_ai_confidence_is_low(
    test_client,
    auth_headers,
    db_session,
    dispatcher_calls,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    async def _fake_ai_classify_ticket(**_: object) -> AIClassificationResult:
        return AIClassificationResult(
            category="general_inquiry",
            subcategory=None,
            priority="P4",
            confidence=0.25,
            reasoning="Confidence too low to trust this answer.",
            model_name="claude-sonnet-4-20250514",
            prompt_version="v1",
        )

    import app.services.ticket_intake as ticket_intake_service

    monkeypatch.setattr(ticket_intake_service, "ai_classify_ticket", _fake_ai_classify_ticket)

    response = await test_client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json=build_ticket_payload(
            idempotency_key="idem-ai-route-2",
            source_record_id="SRC-AI-ROUTE-2",
            correlation_id="corr-ai-route-2",
        ),
    )

    ai_decision = (await db_session.scalars(select(AIDecision))).one()

    assert response.status_code == 201
    assert response.json()["classification_source"] == "rule"
    assert response.json()["category"] == "server_issue"
    assert response.json()["priority"] == "P1"
    assert ai_decision.accepted is False
    assert dispatcher_calls


@pytest.mark.anyio
async def test_resolve_ticket_endpoint_updates_ticket_and_schedules_artifacts(
    test_client,
    auth_headers,
    db_session,
    dispatcher_calls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scheduled_ticket_ids: list[str] = []

    def _fake_schedule_resolution_artifacts(ticket_id) -> None:
        scheduled_ticket_ids.append(str(ticket_id))

    import app.routes.tickets as ticket_routes

    monkeypatch.setattr(ticket_routes, "schedule_resolution_artifacts", _fake_schedule_resolution_artifacts)

    create_response = await test_client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json=build_ticket_payload(
            idempotency_key="idem-resolve-1",
            source_record_id="SRC-RESOLVE-1",
            correlation_id="corr-resolve-1",
        ),
    )
    ticket_id = UUID(create_response.json()["id"])
    ticket = await db_session.get(Ticket, ticket_id)
    assert ticket is not None
    ticket.status = TicketStatus.IN_PROGRESS
    await db_session.commit()

    resolve_response = await test_client.post(
        f"/api/v1/tickets/{ticket_id}/resolve",
        headers=auth_headers,
        json={"resolution_code": "fixed", "resolution_notes": "Restarted the service and confirmed recovery."},
    )

    await db_session.refresh(ticket)
    events = (
        await db_session.scalars(
            select(TicketEvent)
            .where(TicketEvent.ticket_id == ticket_id)
            .order_by(TicketEvent.created_at.asc())
        )
    ).all()

    assert resolve_response.status_code == 200
    assert resolve_response.json()["status"] == "resolved"
    assert resolve_response.json()["resolution_code"] == "fixed"
    assert ticket.status == TicketStatus.RESOLVED
    assert ticket.resolved_at is not None
    assert scheduled_ticket_ids == [str(ticket_id)]
    assert events[-2].event_type == "ticket.resolution_notes_added"
    assert events[-1].event_type == "ticket.status_changed"
    assert dispatcher_calls
