from __future__ import annotations

import pytest


@pytest.mark.anyio
async def test_health_returns_expected_payload(test_client) -> None:
    response = await test_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "gateway",
        "version": "0.1.0",
    }
