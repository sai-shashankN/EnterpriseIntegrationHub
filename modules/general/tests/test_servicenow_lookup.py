from __future__ import annotations

import pytest

from .conftest import base_command


@pytest.mark.anyio
async def test_servicenow_lookup_finds_linked_ticket(test_client, seed_data) -> None:
    del seed_data
    response = await test_client.post(
        "/api/v1/commands",
        json=base_command(
            action="servicenow_lookup",
            payload={"incident_number": "INC0012345"},
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["artifacts"][0]["sync_state"] == "synced"
    assert any(ref["reference"] == "ticket-001" for ref in body["external_refs"])


@pytest.mark.anyio
async def test_servicenow_lookup_returns_failed_when_missing(test_client, seed_data) -> None:
    del seed_data
    response = await test_client.post(
        "/api/v1/commands",
        json=base_command(
            action="servicenow_lookup",
            payload={"incident_number": "INC0099999"},
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "failed"
    assert body["error_code"] == "servicenow_link_not_found"
