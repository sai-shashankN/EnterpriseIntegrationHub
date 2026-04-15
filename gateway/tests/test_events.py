from __future__ import annotations

import pytest


@pytest.mark.anyio
async def test_event_creation(test_client, auth_headers, dispatcher_calls) -> None:
    create_ticket_response = await test_client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json={
            "source_system": "api",
            "source_record_id": "SRC-100",
            "idempotency_key": "idem-100",
            "correlation_id": "corr-100",
            "requester_name": "A User",
            "requester_email": "a.user@example.com",
            "requester_department": "IT",
            "title": "Server down",
            "description": "Server outage in production",
            "requested_service": "ops",
        },
    )
    ticket_id = create_ticket_response.json()["id"]

    response = await test_client.post(
        f"/api/v1/tickets/{ticket_id}/events",
        headers=auth_headers,
        json={
            "event_type": "ticket.comment",
            "actor_type": "operator",
            "actor_id": "user-1",
            "correlation_id": "corr-100",
            "message": "Investigating now.",
            "payload_json": {"note": "manual update"},
            "visibility": "internal",
        },
    )

    assert response.status_code == 201
    assert response.json()["event_type"] == "ticket.comment"
    assert response.json()["payload_json"] == {"note": "manual update"}
    assert dispatcher_calls


@pytest.mark.anyio
async def test_list_ticket_events_returns_events_in_order(
    test_client,
    auth_headers,
    dispatcher_calls,
) -> None:
    create_ticket_response = await test_client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json={
            "source_system": "api",
            "source_record_id": "SRC-101",
            "idempotency_key": "idem-101",
            "correlation_id": "corr-101",
            "requester_name": "B User",
            "requester_email": "b.user@example.com",
            "requester_department": "IT",
            "title": "Server down",
            "description": "Server outage in production",
            "requested_service": "ops",
        },
    )
    ticket_id = create_ticket_response.json()["id"]

    await test_client.post(
        f"/api/v1/tickets/{ticket_id}/events",
        headers=auth_headers,
        json={
            "event_type": "ticket.comment",
            "actor_type": "operator",
            "actor_id": "user-2",
            "correlation_id": "corr-101",
            "message": "First note",
            "payload_json": {"order": 1},
            "visibility": "internal",
        },
    )

    response = await test_client.get(
        f"/api/v1/tickets/{ticket_id}/events",
        headers=auth_headers,
    )

    assert response.status_code == 200
    event_types = [event["event_type"] for event in response.json()]
    assert event_types[:2] == ["ticket.created", "ticket.classified"]
    assert event_types[-1] == "ticket.comment"
    assert dispatcher_calls
