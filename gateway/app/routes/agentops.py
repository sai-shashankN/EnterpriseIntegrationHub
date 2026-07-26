from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import Integer, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agentops.workflow import ITSupportWorkflow
from app.auth import APIKeyAuth
from app.config import get_settings
from app.db.session import get_db_session
from app.models.agent_run import AgentRun, AgentSpan
from app.schemas.agentops import AgentApprovalRequest, AgentRunRequest, AgentRunResponse


router = APIRouter(
    prefix="/api/v1/agentops",
    tags=["agentops"],
    dependencies=[Depends(APIKeyAuth())],
)


def _workflow() -> ITSupportWorkflow:
    return ITSupportWorkflow(get_settings())


def _apply_state(run: AgentRun, state: dict, *, approval_notes: str | None = None) -> None:
    run.status = state.get("status", "failed")
    run.category = state.get("category")
    run.policy_hits = state.get("policy_hits", [])
    run.diagnosis = state.get("diagnosis")
    run.proposed_action = state.get("proposed_action")
    run.risk_level = state.get("risk_level")
    run.approval_required = bool(state.get("approval_required", False))
    run.result_json = state.get("result", {"error": state.get("error", "workflow failed")})
    run.state_json = {
        key: value
        for key, value in state.items()
        if key not in {"spans", "query", "employee_id"}
    }
    run.model_backend = state.get("model_backend", "deterministic")
    run.input_tokens = int(state.get("input_tokens", 0))
    run.output_tokens = int(state.get("output_tokens", 0))
    run.estimated_cost_usd = float(state.get("estimated_cost_usd", 0))
    run.total_latency_ms = sum(int(span["duration_ms"]) for span in state.get("spans", []))
    run.approval_notes = approval_notes if approval_notes is not None else run.approval_notes
    if run.status in {"completed", "blocked", "denied", "failed"}:
        run.finished_at = datetime.now(UTC)


def _add_spans(run: AgentRun, state: dict) -> None:
    for span in state.get("spans", []):
        run.spans.append(
            AgentSpan(
                trace_id=span["trace_id"],
                node_name=span["node_name"],
                status=span["status"],
                duration_ms=span["duration_ms"],
                input_json=span["input_json"],
                output_json=span["output_json"],
                attributes_json=span["attributes_json"],
                started_at=datetime.fromisoformat(span["started_at"]),
                finished_at=datetime.fromisoformat(span["finished_at"]),
            )
        )


async def _load_run(session: AsyncSession, run_id: UUID) -> AgentRun | None:
    result = await session.execute(
        select(AgentRun).options(selectinload(AgentRun.spans)).where(AgentRun.id == run_id)
    )
    return result.scalar_one_or_none()


@router.post("/runs", response_model=AgentRunResponse, status_code=status.HTTP_201_CREATED)
async def create_agent_run(
    payload: AgentRunRequest,
    session: AsyncSession = Depends(get_db_session),
) -> AgentRunResponse:
    state = _workflow().invoke(**payload.model_dump())
    run = AgentRun(
        trace_id=state["trace_id"],
        employee_id=payload.employee_id,
        query=payload.query,
        affected_system=payload.affected_system,
        severity=payload.severity,
        status=state.get("status", "failed"),
        model_backend=state.get("model_backend", "deterministic"),
        prompt_version="it-support-v1",
    )
    _apply_state(run, state)
    _add_spans(run, state)
    session.add(run)
    await session.commit()
    loaded = await _load_run(session, run.id)
    return AgentRunResponse.model_validate(loaded)


@router.get("/runs/{run_id}", response_model=AgentRunResponse)
async def get_agent_run(
    run_id: UUID,
    session: AsyncSession = Depends(get_db_session),
) -> AgentRunResponse:
    run = await _load_run(session, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent run not found.")
    return AgentRunResponse.model_validate(run)


@router.post("/runs/{run_id}/decision", response_model=AgentRunResponse)
async def decide_agent_run(
    run_id: UUID,
    payload: AgentApprovalRequest,
    session: AsyncSession = Depends(get_db_session),
) -> AgentRunResponse:
    run = await _load_run(session, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent run not found.")
    if run.status != "awaiting_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent run is not awaiting approval.",
        )

    run.approved_by = payload.reviewer
    run.approval_notes = payload.notes
    if payload.decision == "deny":
        run.status = "denied"
        run.result_json = {
            "status": "denied",
            "message": "Proposed remediation was denied by a human reviewer.",
            "reviewer": payload.reviewer,
        }
        run.finished_at = datetime.now(UTC)
    else:
        state = _workflow().invoke(
            employee_id=run.employee_id,
            query=run.query,
            affected_system=run.affected_system,
            severity=run.severity,
            trace_id=run.trace_id,
            approval_granted=True,
            approved_by=payload.reviewer,
        )
        _apply_state(run, state, approval_notes=payload.notes)
        _add_spans(run, state)
    await session.commit()
    loaded = await _load_run(session, run.id)
    return AgentRunResponse.model_validate(loaded)


@router.get("/metrics/summary")
async def agentops_metrics(
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, float | int | None]:
    from sqlalchemy import func

    result = await session.execute(
        select(
            func.count(AgentRun.id),
            func.avg(AgentRun.total_latency_ms),
            func.sum(AgentRun.estimated_cost_usd),
            func.sum(AgentRun.approval_required.cast(Integer)),
        )
    )
    total, avg_latency, total_cost, approvals = result.one()
    return {
        "total_runs": total or 0,
        "avg_latency_ms": round(float(avg_latency), 2) if avg_latency is not None else None,
        "total_estimated_cost_usd": round(float(total_cost or 0), 8),
        "approval_required_runs": approvals or 0,
    }
