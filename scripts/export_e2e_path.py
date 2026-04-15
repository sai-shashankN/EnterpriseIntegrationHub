from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID


ROOT = Path(__file__).resolve().parents[1]
GATEWAY_ROOT = ROOT / "gateway"
ARTIFACTS_DIR = ROOT / "artifacts"
DB_PATH = ARTIFACTS_DIR / "enterprise-hub-e2e.sqlite3"
ARTIFACT_PATH = ARTIFACTS_DIR / "ops_outage_e2e.json"

os.environ.setdefault("API_KEY", "demo-api-key")
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{DB_PATH.as_posix()}")
os.environ.setdefault("POSTGRES_USER", "hub")
os.environ.setdefault("POSTGRES_PASSWORD", "changeme")
os.environ.setdefault("POSTGRES_DB", "enterprise_hub")
os.environ.setdefault("N8N_BASIC_AUTH_USER", "admin")
os.environ.setdefault("N8N_BASIC_AUTH_PASSWORD", "changeme")
os.environ.setdefault("N8N_WEBHOOK_URL", "http://localhost:5678/webhook/ticket-processing")
os.environ.setdefault("OPENAI_API_KEY", "")
os.environ.setdefault("AI_CONFIDENCE_THRESHOLD", "0.7")
os.environ.setdefault("AI_MODEL_NAME", "gpt-4.1-mini")
os.environ.setdefault("SERVICENOW_INSTANCE_URL", "")
os.environ.setdefault("SERVICENOW_USERNAME", "")
os.environ.setdefault("SERVICENOW_PASSWORD", "")
os.environ.setdefault("SERVICENOW_SYNC_ENABLED", "false")
os.environ.setdefault("SLACK_WEBHOOK_URL", "")
os.environ.setdefault("DISCORD_WEBHOOK_URL", "")
os.environ.setdefault("NOTIFICATION_CHANNEL", "log")

if str(GATEWAY_ROOT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_ROOT))

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.session import get_db_session
from app.main import create_app
from app.models.event import TicketEvent
from app.models.ticket import Ticket, TicketStatus
from app.models.workflow import WorkflowRun


def ticket_payload() -> dict[str, str]:
    return {
        "source_system": "api",
        "source_record_id": "DEMO-OPS-OUTAGE-001",
        "idempotency_key": "ops-outage-demo-001",
        "correlation_id": "corr-demo-ops-001",
        "requester_name": "Synthetic Demo User",
        "requester_email": "synthetic.demo@example.test",
        "requester_department": "IT",
        "title": "Synthetic production API outage",
        "description": "Synthetic ticket for a production API outage requiring ops triage and resolution.",
        "requested_service": "ops",
        "priority_hint": "P1",
    }


async def export_path() -> dict[str, Any]:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()

    engine = create_async_engine(os.environ["DATABASE_URL"], future=True)
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)

    application = create_app()
    auth_headers = {"X-API-Key": os.environ["API_KEY"]}
    dispatch_calls: list[dict[str, Any]] = []
    scheduled_resolution_artifacts: list[str] = []

    import app.routes.tickets as ticket_routes

    def fake_schedule_ticket_dispatch(**kwargs: Any) -> None:
        dispatch_calls.append(kwargs)

    def fake_schedule_resolution_artifacts(ticket_id: UUID) -> None:
        scheduled_resolution_artifacts.append(str(ticket_id))

    ticket_routes.schedule_ticket_dispatch = fake_schedule_ticket_dispatch
    ticket_routes.schedule_resolution_artifacts = fake_schedule_resolution_artifacts

    async def override_get_db_session():
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    application.dependency_overrides[get_db_session] = override_get_db_session

    try:
        async with application.router.lifespan_context(application):
            transport = ASGITransport(app=application)
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                create_response = await client.post(
                    "/api/v1/tickets",
                    headers=auth_headers,
                    json=ticket_payload(),
                )
                create_payload = create_response.json()
                ticket_id = UUID(create_payload["id"])

                async with session_factory() as session:
                    workflow_run = (
                        await session.scalars(select(WorkflowRun).where(WorkflowRun.ticket_id == ticket_id))
                    ).one()

                callback_response = await client.post(
                    f"/api/v1/workflows/{workflow_run.id}/callback",
                    headers=auth_headers,
                    json={"status": "completed", "error_code": None, "error_message": None},
                )

                async with session_factory() as session:
                    ticket = await session.get(Ticket, ticket_id)
                    assert ticket is not None
                    ticket.status = TicketStatus.IN_PROGRESS
                    await session.commit()

                resolve_response = await client.post(
                    f"/api/v1/tickets/{ticket_id}/resolve",
                    headers=auth_headers,
                    json={
                        "resolution_code": "fixed",
                        "resolution_notes": "Restarted the failing service, confirmed health, and closed the incident.",
                    },
                )

                events_response = await client.get(
                    f"/api/v1/tickets/{ticket_id}/events",
                    headers=auth_headers,
                )
                list_response = await client.get(
                    "/api/v1/tickets",
                    headers=auth_headers,
                    params={"assigned_team": "ops_it", "priority": "P1"},
                )
                final_ticket_response = await client.get(
                    f"/api/v1/tickets/{ticket_id}",
                    headers=auth_headers,
                )

                async with session_factory() as session:
                    workflow_run = (
                        await session.scalars(select(WorkflowRun).where(WorkflowRun.ticket_id == ticket_id))
                    ).one()
                    db_events = (
                        await session.scalars(
                            select(TicketEvent)
                            .where(TicketEvent.ticket_id == ticket_id)
                            .order_by(TicketEvent.created_at.asc())
                        )
                    ).all()

        artifact = {
            "generated_at": datetime.now(UTC).isoformat(),
            "scenario": "ops_outage_ticket_lifecycle",
            "input": ticket_payload(),
            "http_trace": {
                "create_ticket": {
                    "status_code": create_response.status_code,
                    "body": create_payload,
                },
                "workflow_callback": {
                    "status_code": callback_response.status_code,
                    "body": callback_response.json(),
                },
                "resolve_ticket": {
                    "status_code": resolve_response.status_code,
                    "body": resolve_response.json(),
                },
                "list_tickets": {
                    "status_code": list_response.status_code,
                    "body": list_response.json(),
                },
                "get_ticket": {
                    "status_code": final_ticket_response.status_code,
                    "body": final_ticket_response.json(),
                },
                "get_events": {
                    "status_code": events_response.status_code,
                    "body": events_response.json(),
                },
            },
            "captured_dispatches": [_json_safe(item) for item in dispatch_calls],
            "scheduled_resolution_artifacts": scheduled_resolution_artifacts,
            "workflow_run": {
                "id": str(workflow_run.id),
                "workflow_name": workflow_run.workflow_name,
                "status": workflow_run.status,
                "attempt": workflow_run.attempt,
                "started_at": workflow_run.started_at.isoformat(),
                "finished_at": workflow_run.finished_at.isoformat() if workflow_run.finished_at else None,
                "duration_ms": workflow_run.duration_ms,
            },
            "event_types": [event.event_type for event in db_events],
        }

        ARTIFACT_PATH.write_text(f"{json.dumps(artifact, indent=2)}\n", encoding="utf-8")
        return artifact
    finally:
        application.dependency_overrides.clear()
        await engine.dispose()


def main() -> None:
    artifact = asyncio.run(export_path())
    print(json.dumps({"artifact_path": str(ARTIFACT_PATH), "event_types": artifact["event_types"]}, indent=2))


def _json_safe(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


if __name__ == "__main__":
    main()
