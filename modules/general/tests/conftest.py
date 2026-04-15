from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine


MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

for module_name in list(sys.modules):
    if module_name == "app" or module_name.startswith("app."):
        del sys.modules[module_name]


os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(MODULE_ROOT / 'tests' / '.tmp' / 'general-test.db').as_posix()}"

from app.models import Base, ExternalTicketLink, KnowledgeArticle, Ticket, utcnow


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def database_url() -> str:
    database_directory = MODULE_ROOT / "tests" / ".tmp"
    database_directory.mkdir(parents=True, exist_ok=True)
    database_path = database_directory / "general-test.db"
    url = f"sqlite+aiosqlite:///{database_path}"
    os.environ["DATABASE_URL"] = url
    return url


@pytest.fixture(scope="session")
def test_engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(database_url, future=True)
    yield engine
    asyncio.run(engine.dispose())


@pytest.fixture(scope="session")
def async_session_factory(test_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(bind=test_engine, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture(autouse=True)
def reset_database(test_engine: AsyncEngine) -> AsyncIterator[None]:
    async def _reset() -> None:
        async with test_engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
            await connection.run_sync(Base.metadata.create_all)

    asyncio.run(_reset())
    yield


@pytest.fixture
async def db_session(async_session_factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    async with async_session_factory() as session:
        yield session


@pytest.fixture
async def test_client(
    async_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[AsyncClient]:
    import app.main as general_main

    from app.db import close_engine

    await close_engine()

    async def override_get_db_session() -> AsyncIterator[AsyncSession]:
        async with async_session_factory() as session:
            yield session

    general_main.app.dependency_overrides[general_main.get_db_session] = override_get_db_session
    transport = ASGITransport(app=general_main.app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    general_main.app.dependency_overrides.clear()


@pytest.fixture
async def seed_data(db_session: AsyncSession) -> dict[str, Any]:
    tickets = [
        Ticket(
            id="ticket-001",
            correlation_id="corr-001",
            title="Printer queue stuck after driver update",
            description="Users cannot print after the March driver rollout.",
            requested_service="support",
            category="ops",
            status="resolved",
            resolution_summary="Restarting the spooler and clearing the queue restored printing.",
            resolved_at=utcnow(),
        ),
        Ticket(
            id="ticket-002",
            correlation_id="corr-002",
            title="VPN client fails with expired certificate",
            description="Remote employees see certificate validation failures.",
            requested_service="support",
            category="ops",
            status="closed",
            resolution_summary="Deploying the renewed client certificate resolved the VPN issue.",
            resolved_at=utcnow(),
        ),
        Ticket(
            id="ticket-003",
            correlation_id="corr-003",
            title="Benefits portal login assistance",
            description="Employee unable to access benefits portal after password reset.",
            requested_service="support",
            category="hr",
            status="resolved",
            resolution_summary="Resetting SSO entitlements restored portal access.",
            resolved_at=utcnow(),
        ),
    ]
    articles = [
        KnowledgeArticle(
            id="kb-001",
            title="Reset VPN certificates on managed laptops",
            summary="Steps for replacing expired VPN client certificates.",
            body="Use the secure workstation profile, renew the certificate, then relaunch the VPN client.",
            category="ops",
            draft_status="published",
            created_by="system",
        ),
        KnowledgeArticle(
            id="kb-002",
            title="Payroll tax withholding overview",
            summary="Explains tax withholding changes and when employees should update elections.",
            body="Employees can update withholding through the payroll self-service portal.",
            category="hr",
            draft_status="published",
            created_by="system",
        ),
    ]
    links = [
        ExternalTicketLink(
            id="link-001",
            ticket_id="ticket-001",
            system_name="servicenow",
            external_id="INC0012345",
            direction="bidirectional",
            sync_state="synced",
            remote_version="INC0012345",
        )
    ]
    db_session.add_all([*tickets, *articles, *links])
    await db_session.commit()
    return {"tickets": tickets, "articles": articles, "links": links}


def base_command(**overrides: Any) -> dict[str, Any]:
    payload = {
        "command_id": "cmd-general-001",
        "ticket_id": "ticket-general-001",
        "correlation_id": "corr-general-001",
        "module": "general",
        "action": "search_kb",
        "requested_by": "workflow-engine",
        "attempt": 1,
        "dry_run": False,
        "payload": {"query": "vpn certificate", "max_results": 5},
    }
    payload.update(overrides)
    return payload
