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

GATEWAY_ROOT = Path(__file__).resolve().parents[1]
if str(GATEWAY_ROOT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_ROOT))

from app.db.base import Base


os.environ["API_KEY"] = "test-api-key"
os.environ["POSTGRES_USER"] = "hub"
os.environ["POSTGRES_PASSWORD"] = "changeme"
os.environ["POSTGRES_DB"] = "enterprise_hub"
os.environ["N8N_BASIC_AUTH_USER"] = "admin"
os.environ["N8N_BASIC_AUTH_PASSWORD"] = "changeme"
os.environ["N8N_WEBHOOK_URL"] = "http://localhost:5678/webhook/ticket-processing"
os.environ["OPENAI_API_KEY"] = ""
os.environ["AI_CONFIDENCE_THRESHOLD"] = "0.7"
os.environ["AI_MODEL_NAME"] = "gpt-4.1-mini"
os.environ["SERVICENOW_INSTANCE_URL"] = ""
os.environ["SERVICENOW_USERNAME"] = ""
os.environ["SERVICENOW_PASSWORD"] = ""
os.environ["SERVICENOW_SYNC_ENABLED"] = "false"
os.environ["SLACK_WEBHOOK_URL"] = ""
os.environ["DISCORD_WEBHOOK_URL"] = ""
os.environ["NOTIFICATION_CHANNEL"] = "log"


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def test_database_url() -> str:
    database_directory = GATEWAY_ROOT / "tests" / ".tmp"
    database_directory.mkdir(parents=True, exist_ok=True)
    database_path = database_directory / "gateway-test.db"
    database_url = f"sqlite+aiosqlite:///{database_path}"
    os.environ["DATABASE_URL"] = database_url
    return database_url


@pytest.fixture(scope="session")
def settings(test_database_url: str):
    del test_database_url

    from app.config import get_settings

    get_settings.cache_clear()
    return get_settings()


@pytest.fixture
def reset_settings_cache() -> AsyncIterator[None]:
    from app.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(scope="session")
def test_engine(test_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(test_database_url, future=True)
    yield engine
    asyncio.run(engine.dispose())


@pytest.fixture(scope="session")
def async_session_factory(
    test_engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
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
async def db_session(
    async_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with async_session_factory() as session:
        yield session


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"X-API-Key": "test-api-key"}


@pytest.fixture
def runtime_config(settings):
    return settings.load_runtime_config()


@pytest.fixture
def dispatcher_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def _fake_schedule_ticket_dispatch(**kwargs: Any) -> None:
        calls.append(kwargs)

    import app.routes.tickets as tickets_routes
    import app.routes.servicenow as servicenow_routes
    import app.services.servicenow as servicenow_service

    monkeypatch.setattr(tickets_routes, "schedule_ticket_dispatch", _fake_schedule_ticket_dispatch)
    monkeypatch.setattr(servicenow_routes, "schedule_ticket_dispatch", _fake_schedule_ticket_dispatch)
    monkeypatch.setattr(servicenow_service, "schedule_ticket_dispatch", _fake_schedule_ticket_dispatch)
    return calls


@pytest.fixture
async def app(
    async_session_factory: async_sessionmaker[AsyncSession],
    settings,
) -> AsyncIterator[Any]:
    del settings

    from app.db.session import get_db_session
    from app.main import create_app

    application = create_app()

    async def override_get_db_session() -> AsyncIterator[AsyncSession]:
        async with async_session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    application.dependency_overrides[get_db_session] = override_get_db_session

    async with application.router.lifespan_context(application):
        yield application

    application.dependency_overrides.clear()


@pytest.fixture
async def test_client(app) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
