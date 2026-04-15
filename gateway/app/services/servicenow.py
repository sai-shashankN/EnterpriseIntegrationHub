from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select

from app.config import get_settings
from app.db.session import get_session_factory
from app.models.external_link import ExternalTicketLink
from app.models.ticket import Ticket, TicketStatus
from app.schemas.ticket import TicketIntakeRequest
from app.services.audit import record_event
from app.services.n8n_dispatcher import schedule_ticket_dispatch
from app.services.ticket_intake import create_ticket_record, get_existing_ticket_by_idempotency, transition_ticket_status


logger = logging.getLogger(__name__)


class ServiceNowClient:
    def __init__(self, instance_url: str, username: str, password: str):
        self.instance_url = instance_url.rstrip("/")
        self.username = username
        self.password = password

    async def create_incident(self, ticket: dict) -> dict:
        response = await self._request("POST", "", json=ticket)
        return response["result"]

    async def update_incident(self, sys_id: str, updates: dict) -> dict:
        response = await self._request("PATCH", f"/{sys_id}", json=updates)
        return response["result"]

    async def get_incident(self, sys_id: str) -> dict:
        response = await self._request("GET", f"/{sys_id}")
        return response["result"]

    async def get_incidents_since(self, since: datetime) -> list[dict]:
        formatted_since = _ensure_utc(since).strftime("%Y-%m-%d %H:%M:%S")
        response = await self._request(
            "GET",
            "",
            params={"sysparm_query": f"sys_updated_on>={formatted_since}"},
        )
        return response.get("result", [])

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict | None = None,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.instance_url}/api/now/table/incident{path}"
        async with httpx.AsyncClient(timeout=10.0, auth=(self.username, self.password)) as client:
            response = await client.request(
                method,
                url,
                json=json,
                params=params,
                headers={"Content-Type": "application/json", "Accept": "application/json"},
            )
            response.raise_for_status()
            return response.json()


def build_servicenow_client() -> ServiceNowClient:
    settings = get_settings()
    if not (
        settings.servicenow_instance_url
        and settings.servicenow_username
        and settings.servicenow_password
    ):
        raise RuntimeError("ServiceNow is not configured.")
    return ServiceNowClient(
        instance_url=settings.servicenow_instance_url,
        username=settings.servicenow_username,
        password=settings.servicenow_password,
    )


def schedule_servicenow_outbound_sync(ticket_id: UUID) -> asyncio.Task[None] | None:
    settings = get_settings()
    if not settings.servicenow_sync_enabled or not settings.servicenow_instance_url:
        return None
    return asyncio.create_task(_sync_ticket_outbound(ticket_id=ticket_id))


async def create_outbound_link(
    *,
    session,
    ticket_id: UUID,
) -> ExternalTicketLink:
    link = ExternalTicketLink(
        ticket_id=ticket_id,
        system_name="servicenow",
        external_id=None,
        direction="outbound",
        sync_state="pending",
    )
    session.add(link)
    await session.flush()
    return link


async def _sync_ticket_outbound(ticket_id: UUID) -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            ticket = await session.get(Ticket, ticket_id)
            if ticket is None:
                return

            link = await session.scalar(
                select(ExternalTicketLink).where(
                    ExternalTicketLink.ticket_id == ticket_id,
                    ExternalTicketLink.system_name == "servicenow",
                    ExternalTicketLink.direction == "outbound",
                )
            )
            if link is None:
                return

            client = build_servicenow_client()
            result = await client.create_incident(_build_outbound_incident_payload(ticket))
            link.external_id = result.get("sys_id")
            link.remote_version = result.get("number")
            link.sync_state = "synced"
            link.last_sync_at = datetime.now(UTC)

            await record_event(
                session=session,
                ticket_id=ticket.id,
                event_type="ticket.servicenow_synced",
                message="Ticket synced to ServiceNow.",
                correlation_id=ticket.correlation_id,
                payload={"external_id": link.external_id, "number": link.remote_version},
            )
            await session.commit()
        except Exception:
            await session.rollback()
            await _mark_outbound_link_failed(ticket_id=ticket_id)


async def _mark_outbound_link_failed(ticket_id: UUID) -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        link = await session.scalar(
            select(ExternalTicketLink).where(
                ExternalTicketLink.ticket_id == ticket_id,
                ExternalTicketLink.system_name == "servicenow",
                ExternalTicketLink.direction == "outbound",
            )
        )
        if link is None:
            return
        link.sync_state = "failed"
        link.last_sync_at = datetime.now(UTC)
        await session.commit()


async def import_servicenow_incident(
    *,
    payload: dict[str, Any],
    runtime_config,
    session,
) -> tuple[Ticket, bool]:
    sys_id = payload["sys_id"]
    existing_ticket = await get_existing_ticket_by_idempotency(
        session=session,
        source_system="servicenow",
        idempotency_key=sys_id,
    )
    if existing_ticket is not None:
        return existing_ticket, False

    ticket_payload = TicketIntakeRequest(
        source_system="servicenow",
        source_record_id=sys_id,
        idempotency_key=sys_id,
        correlation_id=payload.get("correlation_id") or f"servicenow-{sys_id}",
        requester_name=payload.get("caller_id", "ServiceNow Caller"),
        requester_email=payload.get("u_requester_email", "servicenow@example.com"),
        requester_department=payload.get("u_requester_department", "IT"),
        title=payload.get("short_description") or payload.get("number") or "ServiceNow Incident",
        description=payload.get("description") or payload.get("comments") or "Imported from ServiceNow.",
        requested_service=payload.get("category") or "general",
        priority_hint=_normalize_priority(payload.get("priority")),
    )
    ticket = await create_ticket_record(payload=ticket_payload, session=session, runtime_config=runtime_config)
    session.add(
        ExternalTicketLink(
            ticket_id=ticket.id,
            system_name="servicenow",
            external_id=sys_id,
            direction="inbound",
            sync_state="synced",
            remote_version=payload.get("number"),
            last_sync_at=datetime.now(UTC),
        )
    )
    await session.flush()

    status_value = _map_servicenow_status(payload)
    if status_value and ticket.status != status_value:
        await transition_ticket_status(
            session=session,
            ticket=ticket,
            new_status=status_value,
            correlation_id=ticket.correlation_id,
            message=f"Ticket status synced from ServiceNow to {status_value.value}.",
            payload={"source": "servicenow"},
        )

    return ticket, True


async def poll_servicenow_incidents(since: datetime) -> list[dict]:
    client = build_servicenow_client()
    incidents = await client.get_incidents_since(since)
    settings = get_settings()
    runtime_config = settings.load_runtime_config()
    imported: list[dict] = []
    scheduled_dispatches: list[dict[str, Any]] = []

    session_factory = get_session_factory()
    async with session_factory() as session:
        for incident in incidents:
            link = await session.scalar(
                select(ExternalTicketLink).where(
                    ExternalTicketLink.system_name == "servicenow",
                    ExternalTicketLink.external_id == incident.get("sys_id"),
                )
            )
            if link is None:
                ticket, created = await import_servicenow_incident(
                    payload=incident,
                    runtime_config=runtime_config,
                    session=session,
                )
                imported.append({"ticket_id": str(ticket.id), "created": created})
                if created:
                    scheduled_dispatches.append(
                        {
                            "ticket_id": ticket.id,
                            "workflow_run_id": getattr(ticket, "_workflow_run_id", None),
                            "correlation_id": ticket.correlation_id,
                            "category": ticket.category,
                            "priority": ticket.priority,
                            "assigned_module": ticket.assigned_module,
                        }
                    )
            else:
                ticket = await session.get(Ticket, link.ticket_id)
                if ticket is not None:
                    status_value = _map_servicenow_status(incident)
                    if status_value and ticket.status != status_value:
                        await transition_ticket_status(
                            session=session,
                            ticket=ticket,
                            new_status=status_value,
                            correlation_id=ticket.correlation_id,
                            message=f"Ticket status synced from ServiceNow to {status_value.value}.",
                            payload={"source": "servicenow"},
                        )
                    link.sync_state = "synced"
                    link.remote_version = incident.get("number")
                    link.last_sync_at = datetime.now(UTC)
                    imported.append({"ticket_id": str(ticket.id), "created": False})
        await session.commit()
    for dispatch in scheduled_dispatches:
        schedule_ticket_dispatch(
            webhook_url=settings.n8n_webhook_url,
            ticket_id=dispatch["ticket_id"],
            workflow_run_id=dispatch["workflow_run_id"],
            correlation_id=dispatch["correlation_id"],
            category=dispatch["category"],
            priority=dispatch["priority"],
            assigned_module=dispatch["assigned_module"],
        )
    return imported


def _build_outbound_incident_payload(ticket: Ticket) -> dict[str, Any]:
    return {
        "short_description": ticket.title,
        "description": ticket.description,
        "category": ticket.category or "general_inquiry",
        "priority": ticket.priority or "P3",
        "u_local_ticket_id": str(ticket.id),
        "u_correlation_id": ticket.correlation_id,
    }


def _normalize_priority(priority: Any) -> str | None:
    if priority is None:
        return None
    normalized = str(priority).strip().upper()
    return normalized if normalized in {"P1", "P2", "P3", "P4"} else None


def _map_servicenow_status(payload: dict[str, Any]) -> TicketStatus | None:
    raw_state = str(payload.get("state") or payload.get("incident_state") or payload.get("status") or "").strip().lower()
    state_map = {
        "1": TicketStatus.NEW,
        "new": TicketStatus.NEW,
        "2": TicketStatus.IN_PROGRESS,
        "in progress": TicketStatus.IN_PROGRESS,
        "3": TicketStatus.WAITING_ON_EXTERNAL,
        "on hold": TicketStatus.WAITING_ON_EXTERNAL,
        "6": TicketStatus.RESOLVED,
        "resolved": TicketStatus.RESOLVED,
        "7": TicketStatus.CLOSED,
        "closed": TicketStatus.CLOSED,
    }
    return state_map.get(raw_state)


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
