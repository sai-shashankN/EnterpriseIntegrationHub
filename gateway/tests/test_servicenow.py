from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from app.models.external_link import ExternalTicketLink
from app.models.ticket import Ticket, TicketStatus
from app.services.servicenow import _sync_ticket_outbound, create_outbound_link


class _FakeResponse:
    def __init__(self, payload: dict):
        self._payload = payload
        self.status_code = 200

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class _FailingAsyncClient:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return None

    async def request(self, *args, **kwargs):
        raise httpx.HTTPError("ServiceNow unavailable")


@pytest.mark.anyio
async def test_outbound_sync_creates_servicenow_incident_and_updates_link(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("SERVICENOW_INSTANCE_URL", "https://example.service-now.com")
    monkeypatch.setenv("SERVICENOW_USERNAME", "admin")
    monkeypatch.setenv("SERVICENOW_PASSWORD", "changeme")
    monkeypatch.setenv("SERVICENOW_SYNC_ENABLED", "true")

    class _AsyncClient:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def request(self, *args, **kwargs):
            return _FakeResponse({"result": {"sys_id": "INC-SYS-1", "number": "INC0010001"}})

    import app.services.servicenow as servicenow_service

    monkeypatch.setattr(servicenow_service.httpx, "AsyncClient", _AsyncClient)

    ticket = Ticket(
        source_system="api",
        source_record_id="SRC-SN-1",
        idempotency_key="idem-sn-1",
        correlation_id="corr-sn-1",
        requester_name="Morgan Ops",
        requester_email="morgan.ops@example.com",
        requester_department="IT",
        title="Server outage",
        description="Production service is unavailable.",
        requested_service="ops",
        category="server_issue",
        priority="P1",
        status=TicketStatus.ROUTED,
    )
    db_session.add(ticket)
    await db_session.flush()
    ticket_id = ticket.id
    await create_outbound_link(session=db_session, ticket_id=ticket.id)
    await db_session.commit()

    await _sync_ticket_outbound(ticket_id)

    db_session.expire_all()
    link = (
        await db_session.scalars(
            select(ExternalTicketLink).where(ExternalTicketLink.ticket_id == ticket_id)
        )
    ).one()

    assert link.sync_state == "synced"
    assert link.external_id == "INC-SYS-1"
    assert link.remote_version == "INC0010001"


@pytest.mark.anyio
async def test_inbound_webhook_creates_local_ticket_with_servicenow_source(
    test_client,
    auth_headers,
    db_session,
    dispatcher_calls,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("SERVICENOW_INSTANCE_URL", "https://example.service-now.com")
    monkeypatch.setenv("SERVICENOW_SYNC_ENABLED", "true")

    payload = {
        "sys_id": "SN-IN-1",
        "number": "INC0012345",
        "short_description": "Payroll access issue",
        "description": "Employee cannot access payroll portal.",
        "category": "payroll",
        "caller_id": "ServiceNow Caller",
        "u_requester_email": "caller@example.com",
        "u_requester_department": "HR",
        "state": "new",
    }

    response = await test_client.post(
        "/api/v1/servicenow/webhook",
        headers=auth_headers,
        json=payload,
    )

    ticket = (
        await db_session.scalars(select(Ticket).where(Ticket.source_record_id == "SN-IN-1"))
    ).one()
    link = (
        await db_session.scalars(
            select(ExternalTicketLink).where(ExternalTicketLink.ticket_id == ticket.id)
        )
    ).one()

    assert response.status_code == 200
    assert response.json()["created"] is True
    assert ticket.source_system == "servicenow"
    assert link.direction == "inbound"
    assert link.sync_state == "synced"
    assert dispatcher_calls


@pytest.mark.anyio
async def test_inbound_webhook_is_idempotent_for_same_servicenow_incident(
    test_client,
    auth_headers,
    db_session,
    dispatcher_calls,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("SERVICENOW_INSTANCE_URL", "https://example.service-now.com")
    monkeypatch.setenv("SERVICENOW_SYNC_ENABLED", "true")

    payload = {
        "sys_id": "SN-IN-2",
        "number": "INC0099999",
        "short_description": "Disk alert",
        "description": "Low disk space on app server.",
        "category": "storage",
        "state": "new",
    }

    first_response = await test_client.post(
        "/api/v1/servicenow/webhook",
        headers=auth_headers,
        json=payload,
    )
    second_response = await test_client.post(
        "/api/v1/servicenow/webhook",
        headers=auth_headers,
        json=payload,
    )

    tickets = (
        await db_session.scalars(select(Ticket).where(Ticket.source_record_id == "SN-IN-2"))
    ).all()

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert first_response.json()["created"] is True
    assert second_response.json()["created"] is False
    assert len(tickets) == 1
    assert dispatcher_calls


@pytest.mark.anyio
async def test_outbound_sync_marks_link_failed_on_servicenow_error(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("SERVICENOW_INSTANCE_URL", "https://example.service-now.com")
    monkeypatch.setenv("SERVICENOW_USERNAME", "admin")
    monkeypatch.setenv("SERVICENOW_PASSWORD", "changeme")
    monkeypatch.setenv("SERVICENOW_SYNC_ENABLED", "true")

    import app.services.servicenow as servicenow_service

    monkeypatch.setattr(servicenow_service.httpx, "AsyncClient", _FailingAsyncClient)

    ticket = Ticket(
        source_system="api",
        source_record_id="SRC-SN-2",
        idempotency_key="idem-sn-2",
        correlation_id="corr-sn-2",
        requester_name="Morgan Ops",
        requester_email="morgan.ops@example.com",
        requester_department="IT",
        title="Server outage",
        description="Production service is unavailable.",
        requested_service="ops",
        category="server_issue",
        priority="P1",
        status=TicketStatus.ROUTED,
    )
    db_session.add(ticket)
    await db_session.flush()
    ticket_id = ticket.id
    await create_outbound_link(session=db_session, ticket_id=ticket.id)
    await db_session.commit()

    await _sync_ticket_outbound(ticket_id)

    db_session.expire_all()
    link = (
        await db_session.scalars(
            select(ExternalTicketLink).where(ExternalTicketLink.ticket_id == ticket_id)
        )
    ).one()

    assert link.sync_state == "failed"
    assert link.last_sync_at is not None
