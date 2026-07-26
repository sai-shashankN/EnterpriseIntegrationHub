from __future__ import annotations

import pytest


@pytest.mark.anyio
async def test_agentops_run_and_human_approval_are_persisted(test_client, auth_headers):
    created = await test_client.post(
        "/api/v1/agentops/runs",
        headers=auth_headers,
        json={
            "employee_id": "E-900",
            "query": "Payroll production outage, please restart the service",
            "affected_system": "payroll-prod",
            "severity": "P1",
        },
    )
    assert created.status_code == 201
    run = created.json()
    assert run["status"] == "awaiting_approval"
    assert run["approval_required"] is True
    assert len(run["spans"]) == 6

    approved = await test_client.post(
        f"/api/v1/agentops/runs/{run['id']}/decision",
        headers=auth_headers,
        json={
            "reviewer": "incident.commander@example.com",
            "decision": "approve",
            "notes": "INC-4201 approved emergency restart.",
        },
    )
    assert approved.status_code == 200
    body = approved.json()
    assert body["status"] == "completed"
    assert body["approved_by"] == "incident.commander@example.com"
    assert body["result_json"]["status"] == "completed"
    assert len(body["spans"]) == 13

    fetched = await test_client.get(f"/api/v1/agentops/runs/{run['id']}", headers=auth_headers)
    assert fetched.status_code == 200
    assert fetched.json()["trace_id"] == run["trace_id"]


@pytest.mark.anyio
async def test_agentops_denial_prevents_execution(test_client, auth_headers):
    created = await test_client.post(
        "/api/v1/agentops/runs",
        headers=auth_headers,
        json={
            "employee_id": "E-901",
            "query": "Possible malware compromise on my laptop",
            "affected_system": "laptop-901",
            "severity": "P2",
        },
    )
    run = created.json()
    denied = await test_client.post(
        f"/api/v1/agentops/runs/{run['id']}/decision",
        headers=auth_headers,
        json={"reviewer": "soc.lead@example.com", "decision": "deny", "notes": "Investigate first."},
    )
    assert denied.status_code == 200
    assert denied.json()["status"] == "denied"
    assert denied.json()["result_json"]["status"] == "denied"


@pytest.mark.anyio
async def test_agentops_metrics_are_structured(test_client, auth_headers):
    await test_client.post(
        "/api/v1/agentops/runs",
        headers=auth_headers,
        json={
            "employee_id": "E-902",
            "query": "My VPN connection does not work",
            "affected_system": "corporate-vpn",
            "severity": "P3",
        },
    )
    response = await test_client.get("/api/v1/agentops/metrics/summary", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["total_runs"] == 1
    assert response.json()["avg_latency_ms"] is not None
