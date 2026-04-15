from __future__ import annotations

import pytest


@pytest.mark.anyio
async def test_payroll_rest_endpoints_return_data(test_client) -> None:
    list_response = await test_client.get("/api/v1/payroll/employees")
    assert list_response.status_code == 200
    employees = list_response.json()
    assert len(employees) == 5

    detail_response = await test_client.get("/api/v1/payroll/employees/HR-1001")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["employee_name"] == "Avery Brooks"

    stubs_response = await test_client.get("/api/v1/payroll/employees/HR-1001/pay-stubs")
    assert stubs_response.status_code == 200
    stubs = stubs_response.json()
    assert len(stubs) == 2


@pytest.mark.anyio
async def test_payroll_rest_endpoint_returns_404_for_unknown_employee(test_client) -> None:
    response = await test_client.get("/api/v1/payroll/employees/HR-404")

    assert response.status_code == 404
