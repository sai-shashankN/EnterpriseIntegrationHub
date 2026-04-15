from __future__ import annotations

import json
from typing import Any

import pytest

from .conftest import base_command


@pytest.mark.anyio
async def test_onboard_employee_creates_checklist_and_calls_ad_provisioning(
    test_client,
    checklist_store,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class CompletedProcess:
        returncode = 0
        stdout = json.dumps(
            {
                "status": "created",
                "username": "taylor.reed",
                "email": "taylor.reed@example.demo",
                "department": "Engineering",
                "ou": "OU=Engineering,DC=enterprise,DC=demo",
            }
        )
        stderr = ""

    def fake_run(command: list[str], capture_output: bool, text: bool, check: bool) -> CompletedProcess:
        captured["command"] = command
        assert capture_output is True
        assert text is True
        assert check is False
        return CompletedProcess()

    monkeypatch.setattr("app.main.subprocess.run", fake_run)

    response = await test_client.post("/api/v1/commands", json=base_command())

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert any(item["item"] == "ad_account_provisioning" for item in body["artifacts"])
    assert any(ref["system"] == "mock_ad" and ref["reference"] == "taylor.reed" for ref in body["external_refs"])
    assert captured["command"][0].lower().endswith(("pwsh.exe", "powershell.exe")) or captured["command"][0] == "pwsh"
    assert captured["command"][1] == "-File"

    saved = json.loads(checklist_store.read_text(encoding="utf-8"))
    assert saved[0]["type"] == "onboarding"
    assert saved[0]["employee_email"] == "taylor.reed@example.demo"


@pytest.mark.anyio
async def test_onboard_employee_validates_required_fields(test_client) -> None:
    command = base_command()
    command["payload"].pop("manager_name")

    response = await test_client.post("/api/v1/commands", json=command)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "failed"
    assert body["error_code"] == "validation_error"
