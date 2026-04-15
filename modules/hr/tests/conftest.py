from __future__ import annotations

import os
import sys
from uuid import uuid4
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient


MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

for module_name in list(sys.modules):
    if module_name == "app" or module_name.startswith("app."):
        del sys.modules[module_name]


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def checklist_store(monkeypatch: pytest.MonkeyPatch) -> Path:
    import app.main as hr_main
    store_dir = MODULE_ROOT / "tests" / ".tmp"
    store_dir.mkdir(parents=True, exist_ok=True)
    store_path = store_dir / f"hr-checklists-{uuid4()}.json"

    monkeypatch.setattr(hr_main, "DEFAULT_STORE_PATH", store_path)
    return store_path


@pytest.fixture
async def test_client() -> AsyncClient:
    import app.main as hr_main

    transport = ASGITransport(app=hr_main.app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


def base_command(**overrides: Any) -> dict[str, Any]:
    payload = {
        "command_id": "cmd-hr-001",
        "ticket_id": "ticket-hr-001",
        "correlation_id": "corr-hr-001",
        "module": "hr",
        "action": "onboard_employee",
        "requested_by": "workflow-engine",
        "attempt": 1,
        "dry_run": False,
        "payload": {
            "employee_name": "Taylor Reed",
            "employee_email": "taylor.reed@example.demo",
            "department": "Engineering",
            "start_date": "2026-05-01",
            "manager_name": "Priya Singh",
            "role_title": "Solutions Engineer",
        },
    }
    payload.update(overrides)
    return payload
