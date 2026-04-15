from __future__ import annotations

import pytest

from .conftest import base_command


@pytest.mark.anyio
async def test_payroll_inquiry_returns_mock_data(test_client) -> None:
    response = await test_client.post(
        "/api/v1/commands",
        json=base_command(
            action="payroll_inquiry",
            payload={"employee_id": "HR-1002", "inquiry_type": "benefits"},
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert any(item["type"] == "benefits" for item in body["artifacts"])
    assert any(ref["reference"] == "HR-1002" for ref in body["external_refs"])


@pytest.mark.anyio
async def test_payroll_inquiry_fails_for_unknown_employee(test_client) -> None:
    response = await test_client.post(
        "/api/v1/commands",
        json=base_command(
            action="payroll_inquiry",
            payload={"employee_id": "HR-9999", "inquiry_type": "pay_stub"},
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "failed"
    assert body["error_code"] == "employee_not_found"
