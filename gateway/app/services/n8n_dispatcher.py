from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workflow import WorkflowRun


logger = logging.getLogger(__name__)


async def create_workflow_run(
    *,
    session: AsyncSession,
    ticket_id: UUID,
    correlation_id: str,
    workflow_name: str = "ticket_processing",
    status: str = "dispatched",
    attempt: int = 1,
) -> WorkflowRun:
    workflow_run = WorkflowRun(
        ticket_id=ticket_id,
        workflow_name=workflow_name,
        status=status,
        attempt=attempt,
        correlation_id=correlation_id,
    )
    session.add(workflow_run)
    await session.flush()
    return workflow_run


def schedule_ticket_dispatch(
    *,
    webhook_url: str,
    ticket_id: UUID,
    workflow_run_id: UUID | None,
    correlation_id: str,
    category: str | None,
    priority: str | None,
    assigned_module: str | None,
) -> asyncio.Task[None]:
    return asyncio.create_task(
        _post_ticket_dispatch(
            webhook_url=webhook_url,
            ticket_id=ticket_id,
            workflow_run_id=workflow_run_id,
            correlation_id=correlation_id,
            category=category,
            priority=priority,
            assigned_module=assigned_module,
        )
    )


async def _post_ticket_dispatch(
    *,
    webhook_url: str,
    ticket_id: UUID,
    workflow_run_id: UUID | None,
    correlation_id: str,
    category: str | None,
    priority: str | None,
    assigned_module: str | None,
) -> None:
    payload = build_dispatch_payload(
        ticket_id=ticket_id,
        workflow_run_id=workflow_run_id,
        correlation_id=correlation_id,
        category=category,
        priority=priority,
        assigned_module=assigned_module,
    )

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(
                webhook_url,
                json=payload,
                headers={"X-Correlation-ID": correlation_id},
            )
            logger.info(
                "workflow.dispatch.completed",
                extra={
                    "hub_module": "gateway",
                    "action": "workflow_dispatch",
                    "status_code": response.status_code,
                },
            )
    except Exception:
        logger.exception(
            "workflow.dispatch.failed",
            extra={"hub_module": "gateway", "action": "workflow_dispatch"},
        )


def build_dispatch_payload(
    *,
    ticket_id: UUID,
    workflow_run_id: UUID | None,
    correlation_id: str,
    category: str | None,
    priority: str | None,
    assigned_module: str | None,
) -> dict[str, Any]:
    return {
        "ticket_id": str(ticket_id),
        "workflow_run_id": str(workflow_run_id) if workflow_run_id is not None else None,
        "correlation_id": correlation_id,
        "category": category,
        "priority": priority,
        "assigned_module": assigned_module,
    }
