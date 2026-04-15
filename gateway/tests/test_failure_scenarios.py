from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.models.external_link import ExternalTicketLink
from app.models.sla import SLADeadline
from app.models.ticket import ClassificationSource, Ticket, TicketStatus
from app.schemas.ai import AIClassificationResult
from app.services.n8n_dispatcher import _post_ticket_dispatch
from app.services.servicenow import _sync_ticket_outbound, create_outbound_link
from app.services.sla_monitor import check_sla_breaches
from app.services.ticket_intake import classify_ticket_with_fallback


def build_ticket_payload(
    *,
    idempotency_key: str,
    source_record_id: str,
    correlation_id: str,
) -> dict[str, str]:
    return {
        "source_system": "api",
        "source_record_id": source_record_id,
        "idempotency_key": idempotency_key,
        "correlation_id": correlation_id,
        "requester_name": "Synthetic User",
        "requester_email": "synthetic.user@example.test",
        "requester_department": "IT",
        "title": "Server down",
        "description": "urgent production down with 503 responses",
        "requested_service": "ops",
    }


class _FailingAsyncClient:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return None

    async def post(self, *args, **kwargs):
        raise httpx.ConnectError("Connection refused")


class _FailingHttpErrorClient(_FailingAsyncClient):
    async def post(self, *args, **kwargs):
        raise httpx.HTTPError("n8n unavailable")


@pytest.mark.anyio
async def test_module_is_unreachable_handled_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.n8n_dispatcher.httpx.AsyncClient", _FailingAsyncClient)

    await _post_ticket_dispatch(
        webhook_url="http://localhost:5678/webhook/ticket-processing",
        ticket_id=uuid4(),
        workflow_run_id=uuid4(),
        correlation_id="corr-module-down",
        category="server_issue",
        priority="P1",
        assigned_module="ops",
    )


@pytest.mark.anyio
async def test_database_is_unreachable_raises_operational_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FailingTransaction:
        async def __aenter__(self):
            return None

        async def __aexit__(self, exc_type, exc, tb):
            return None

    class _FailingSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        def begin(self):
            return _FailingTransaction()

        async def execute(self, *args, **kwargs):
            raise OperationalError("SELECT * FROM ticket", {}, RuntimeError("db offline"))

    monkeypatch.setattr("app.services.sla_monitor.get_session_factory", lambda: (lambda: _FailingSession()))

    with pytest.raises(OperationalError):
        await check_sla_breaches()


@pytest.mark.anyio
async def test_n8n_dispatch_fails_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.n8n_dispatcher.httpx.AsyncClient", _FailingHttpErrorClient)

    await _post_ticket_dispatch(
        webhook_url="http://localhost:5678/webhook/ticket-processing",
        ticket_id=uuid4(),
        workflow_run_id=uuid4(),
        correlation_id="corr-n8n-down",
        category="server_issue",
        priority="P1",
        assigned_module="ops",
    )


@pytest.mark.anyio
async def test_ai_classification_failure_falls_back_to_rules(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    ticket = Ticket(
        source_system="api",
        source_record_id="SRC-AI-FAIL-1",
        idempotency_key="idem-ai-fail-1",
        correlation_id="corr-ai-fail-1",
        requester_name="Synthetic User",
        requester_email="synthetic.user@example.test",
        requester_department="IT",
        title="Server unavailable",
        description="urgent production down with 503 responses",
        requested_service="ops",
        status=TicketStatus.NEW,
    )
    db_session.add(ticket)
    await db_session.flush()

    async def _failing_classifier(**_: object) -> AIClassificationResult:
        raise RuntimeError("ai unavailable")

    monkeypatch.setattr("app.services.ticket_intake.ai_classify_ticket", _failing_classifier)

    result = await classify_ticket_with_fallback(session=db_session, ticket=ticket)

    assert result["payload"]["fallback_reason"] == "error"
    assert ticket.classification_source == ClassificationSource.RULE


@pytest.mark.anyio
async def test_servicenow_sync_failure_marks_link_failed(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("SERVICENOW_INSTANCE_URL", "https://example.service-now.com")
    monkeypatch.setenv("SERVICENOW_USERNAME", "admin")
    monkeypatch.setenv("SERVICENOW_PASSWORD", "changeme")
    monkeypatch.setenv("SERVICENOW_SYNC_ENABLED", "true")

    class _ServiceNowFailingClient:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def request(self, *args, **kwargs):
            raise httpx.HTTPError("ServiceNow unavailable")

    monkeypatch.setattr("app.services.servicenow.httpx.AsyncClient", _ServiceNowFailingClient)

    ticket = Ticket(
        source_system="api",
        source_record_id="SRC-SN-FAIL",
        idempotency_key="idem-sn-fail",
        correlation_id="corr-sn-fail",
        requester_name="Synthetic User",
        requester_email="synthetic.user@example.test",
        requester_department="IT",
        title="Synthetic ServiceNow sync",
        description="Synthetic ServiceNow failure path.",
        requested_service="ops",
        category="server_issue",
        priority="P1",
        status=TicketStatus.ROUTED,
    )
    db_session.add(ticket)
    await db_session.flush()
    ticket_id = ticket.id
    await create_outbound_link(session=db_session, ticket_id=ticket_id)
    await db_session.commit()

    await _sync_ticket_outbound(ticket_id)

    db_session.expire_all()
    link = await db_session.scalar(
        select(ExternalTicketLink).where(ExternalTicketLink.ticket_id == ticket_id)
    )
    assert link is not None
    assert link.sync_state == "failed"


@pytest.mark.anyio
async def test_invalid_ticket_status_transition_returns_conflict(
    test_client,
    auth_headers,
    dispatcher_calls,
) -> None:
    create_response = await test_client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json=build_ticket_payload(
            idempotency_key="idem-invalid-status",
            source_record_id="SRC-INVALID-STATUS",
            correlation_id="corr-invalid-status",
        ),
    )
    ticket_id = create_response.json()["id"]

    response = await test_client.post(
        f"/api/v1/tickets/{ticket_id}/resolve",
        headers=auth_headers,
        json={"resolution_code": "fixed"},
    )

    assert response.status_code == 409
    assert dispatcher_calls


@pytest.mark.anyio
async def test_sla_breach_detection_with_no_breaches(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    ticket = Ticket(
        source_system="api",
        source_record_id="SRC-SLA-NONE",
        idempotency_key="idem-sla-none",
        correlation_id="corr-sla-none",
        requester_name="Synthetic User",
        requester_email="synthetic.user@example.test",
        requester_department="IT",
        title="Synthetic healthy ticket",
        description="Synthetic non-breached ticket.",
        requested_service="ops",
        category="server_issue",
        priority="P1",
        status=TicketStatus.IN_PROGRESS,
        first_response_at=now - timedelta(minutes=5),
        response_due_at=now + timedelta(minutes=20),
        resolution_due_at=now + timedelta(hours=1),
        created_at=now - timedelta(hours=1),
        updated_at=now - timedelta(hours=1),
    )
    db_session.add(ticket)
    await db_session.flush()
    db_session.add(
        SLADeadline(
            ticket_id=ticket.id,
            policy_version="1.0",
            response_due_at=ticket.response_due_at,
            resolution_due_at=ticket.resolution_due_at,
            escalation_level=0,
            last_evaluated_at=now - timedelta(hours=1),
        )
    )
    await db_session.commit()

    async def _noop_notification(**_: object):
        return True

    monkeypatch.setattr("app.services.sla_monitor.notify_ticket_escalated", _noop_notification)
    monkeypatch.setattr("app.services.sla_monitor.notify_sla_breach", _noop_notification)

    result = await check_sla_breaches()
    assert result == []


@pytest.mark.anyio
async def test_sla_breach_detection_with_mixed_breaches(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    response_ticket = Ticket(
        source_system="api",
        source_record_id="SRC-SLA-MIX-1",
        idempotency_key="idem-sla-mix-1",
        correlation_id="corr-sla-mix-1",
        requester_name="Synthetic User",
        requester_email="synthetic.user@example.test",
        requester_department="IT",
        title="Synthetic response breach",
        description="Synthetic response breach ticket.",
        requested_service="ops",
        category="server_issue",
        priority="P1",
        status=TicketStatus.IN_PROGRESS,
        response_due_at=now - timedelta(minutes=15),
        resolution_due_at=now + timedelta(hours=2),
        created_at=now - timedelta(hours=1),
        updated_at=now - timedelta(hours=1),
    )
    resolution_ticket = Ticket(
        source_system="api",
        source_record_id="SRC-SLA-MIX-2",
        idempotency_key="idem-sla-mix-2",
        correlation_id="corr-sla-mix-2",
        requester_name="Synthetic User",
        requester_email="synthetic.user@example.test",
        requester_department="IT",
        title="Synthetic resolution breach",
        description="Synthetic resolution breach ticket.",
        requested_service="ops",
        category="server_issue",
        priority="P1",
        status=TicketStatus.IN_PROGRESS,
        first_response_at=now - timedelta(hours=2),
        response_due_at=now - timedelta(hours=3),
        resolution_due_at=now - timedelta(minutes=30),
        created_at=now - timedelta(hours=4),
        updated_at=now - timedelta(hours=4),
    )
    db_session.add_all([response_ticket, resolution_ticket])
    await db_session.flush()
    db_session.add_all(
        [
            SLADeadline(
                ticket_id=response_ticket.id,
                policy_version="1.0",
                response_due_at=response_ticket.response_due_at,
                resolution_due_at=response_ticket.resolution_due_at,
                escalation_level=0,
                last_evaluated_at=now - timedelta(hours=1),
            ),
            SLADeadline(
                ticket_id=resolution_ticket.id,
                policy_version="1.0",
                response_due_at=resolution_ticket.response_due_at,
                resolution_due_at=resolution_ticket.resolution_due_at,
                escalation_level=0,
                last_evaluated_at=now - timedelta(hours=1),
            ),
        ]
    )
    await db_session.commit()

    async def _noop_notification(**_: object):
        return True

    monkeypatch.setattr("app.services.sla_monitor.notify_ticket_escalated", _noop_notification)
    monkeypatch.setattr("app.services.sla_monitor.notify_sla_breach", _noop_notification)

    result = await check_sla_breaches()

    assert len(result) == 2
    assert {item["status"] for item in result} == {"escalated", "manual_review"}
