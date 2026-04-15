from __future__ import annotations

import pytest

from .conftest import base_command


@pytest.mark.anyio
async def test_suggest_resolution_returns_past_resolved_tickets(test_client, seed_data) -> None:
    del seed_data
    response = await test_client.post(
        "/api/v1/commands",
        json=base_command(
            action="suggest_resolution",
            payload={
                "ticket_title": "Printing outage after update",
                "ticket_description": "The print spooler appears frozen on multiple devices.",
                "ticket_category": "ops",
            },
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert len(body["artifacts"]) == 2
    assert "spooler" in body["artifacts"][0]["resolution_summary"].lower()
