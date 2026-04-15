from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI
from pydantic import BaseModel, Field


BASE_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = Path(os.getenv("OPS_SCRIPTS_DIR", str(BASE_DIR.parent / "scripts")))
POWERSHELL_EXECUTABLE = os.getenv("POWERSHELL_EXECUTABLE") or shutil.which("pwsh") or shutil.which("powershell") or "pwsh"


class ModuleCommand(BaseModel):
    command_id: str
    ticket_id: str
    correlation_id: str
    module: str
    action: str
    requested_by: str
    attempt: int
    dry_run: bool
    payload: dict[str, Any]


class ModuleResult(BaseModel):
    command_id: str
    status: Literal["accepted", "completed", "failed", "manual_review"]
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int
    external_refs: list[dict[str, Any]] = Field(default_factory=list)
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None


class OpsExecutionError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def build_result(
    command: ModuleCommand,
    started_at: datetime,
    *,
    status: Literal["accepted", "completed", "failed", "manual_review"],
    artifacts: list[dict[str, Any]] | None = None,
    external_refs: list[dict[str, Any]] | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
) -> ModuleResult:
    finished_at = utcnow()
    return ModuleResult(
        command_id=command.command_id,
        status=status,
        started_at=started_at,
        finished_at=finished_at,
        duration_ms=max(int((finished_at - started_at).total_seconds() * 1000), 0),
        external_refs=external_refs or [],
        artifacts=artifacts or [],
        error_code=error_code,
        error_message=error_message,
    )


def script_command(script_name: str, args: list[str]) -> list[str]:
    return [POWERSHELL_EXECUTABLE, "-File", str(SCRIPTS_DIR / script_name), *args]


def run_script(script_name: str, args: list[str]) -> Any:
    result = subprocess.run(
        script_command(script_name, args),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        message = result.stderr.strip()
        if not message:
            try:
                payload = json.loads(result.stdout or "{}")
                message = payload.get("details") or payload.get("error") or "PowerShell script failed"
            except json.JSONDecodeError:
                message = "PowerShell script failed"
        raise OpsExecutionError("powershell_error", message)
    try:
        return json.loads(result.stdout or "null")
    except json.JSONDecodeError as exc:
        raise OpsExecutionError("invalid_script_output", "PowerShell script returned invalid JSON") from exc


def get_action_mapping(command: ModuleCommand) -> tuple[str, list[str]]:
    payload = command.payload
    if command.action == "health_check":
        return "HealthCheck.ps1", []
    if command.action == "inventory":
        return "Inventory.ps1", []
    if command.action == "parse_event_log":
        args = [
            "-LogName",
            str(payload.get("log_name", "System")),
            "-MaxEvents",
            str(payload.get("max_events", 50)),
            "-Level",
            str(payload.get("level", "Error")),
        ]
        return "EventLogParser.ps1", args
    if command.action == "remediate":
        args = ["-Action", str(payload.get("action", ""))]
        if payload.get("service_name"):
            args.extend(["-ServiceName", str(payload["service_name"])])
        return "Remediate.ps1", args
    if command.action == "ad_provision":
        args = [
            "-Action",
            str(payload.get("action", "")),
            "-EmployeeName",
            str(payload.get("employee_name", "")),
            "-EmployeeEmail",
            str(payload.get("employee_email", "")),
        ]
        if payload.get("department"):
            args.extend(["-Department", str(payload["department"])])
        return "ADProvisioning.ps1", args
    raise OpsExecutionError("unsupported_action", f"Unsupported ops action: {command.action}")


app = FastAPI(title="Enterprise Integration Hub Ops Module API", version="0.2.0")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "ops-api", "version": "0.2.0"}


@app.post("/api/v1/commands", response_model=ModuleResult)
async def execute_command(command: ModuleCommand) -> ModuleResult:
    started_at = utcnow()
    try:
        script_name, args = get_action_mapping(command)
        if command.dry_run:
            return build_result(
                command,
                started_at,
                status="accepted",
                artifacts=[{"type": "dry_run", "script": script_name, "arguments": args}],
            )
        payload = run_script(script_name, args)
        return build_result(
            command,
            started_at,
            status="completed",
            artifacts=[{"type": "script_output", "script": script_name, "output": payload}],
            external_refs=[{"system": "ops_script", "reference": script_name}],
        )
    except OpsExecutionError as exc:
        return build_result(
            command,
            started_at,
            status="failed",
            error_code=exc.code,
            error_message=exc.message,
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8003)
