from __future__ import annotations

import json

import pytest

from .conftest import base_command


@pytest.mark.anyio
async def test_offboard_employee_disables_account(test_client, monkeypatch: pytest.MonkeyPatch) -> None:
    class CompletedProcess:
        returncode = 0
        stdout = json.dumps({"status": "disabled", "username": "taylor.reed", "email": "taylor.reed@example.demo"})
        stderr = ""

    def fake_run(command, capture_output, text, check):
        assert "-Action" in command
        assert "Disable" in command
        return CompletedProcess()

    monkeypatch.setattr("app.main.subprocess.run", fake_run)

    response = await test_client.post(
        "/api/v1/commands",
        json=base_command(
            action="offboard_employee",
            payload={
                "employee_name": "Taylor Reed",
                "employee_email": "taylor.reed@example.demo",
                "department": "Engineering",
                "last_day": "2026-05-31",
            },
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["artifacts"][0]["item"] == "ad_account_disable"
    assert body["artifacts"][0]["status"] == "disabled"
