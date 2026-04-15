from __future__ import annotations

import pytest

from .conftest import base_command


@pytest.mark.anyio
async def test_kb_search_returns_results(test_client, seed_data) -> None:
    del seed_data
    response = await test_client.post("/api/v1/commands", json=base_command())

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["artifacts"][0]["title"] == "Reset VPN certificates on managed laptops"
    assert body["artifacts"][0]["relevance_score"] >= 1
