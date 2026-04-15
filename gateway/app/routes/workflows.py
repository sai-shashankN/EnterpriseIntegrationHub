from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import APIKeyAuth
from app.db.session import get_db_session
from app.models.workflow import WorkflowRun
from app.schemas.event import WorkflowCallbackRequest
from app.services.audit import record_event


router = APIRouter(prefix="/api/v1/workflows", tags=["workflows"])


@router.post(
    "/{workflow_run_id}/callback",
    dependencies=[Depends(APIKeyAuth())],
)
async def workflow_callback(
    workflow_run_id: UUID,
    payload: WorkflowCallbackRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    if payload.status not in {"completed", "failed"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Workflow status must be completed or failed.",
        )

    workflow_run = await session.get(WorkflowRun, workflow_run_id)
    if workflow_run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow run not found.")

    finished_at = datetime.now(UTC)
    started_at = _ensure_utc(workflow_run.started_at)
    workflow_run.status = payload.status
    workflow_run.finished_at = finished_at
    workflow_run.duration_ms = int((finished_at - started_at).total_seconds() * 1000)
    workflow_run.error_code = payload.error_code

    await record_event(
        session=session,
        ticket_id=workflow_run.ticket_id,
        event_type=f"ticket.workflow_{payload.status}",
        message=f"Workflow callback received with status {payload.status}.",
        correlation_id=workflow_run.correlation_id,
        causation_id=str(workflow_run.id),
        payload={
            "workflow_run_id": str(workflow_run.id),
            "status": payload.status,
            "error_code": payload.error_code,
            "error_message": payload.error_message,
            "request_correlation_id": getattr(request.state, "correlation_id", None),
        },
    )

    await session.commit()
    return {"workflow_run_id": str(workflow_run.id), "status": workflow_run.status}


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
