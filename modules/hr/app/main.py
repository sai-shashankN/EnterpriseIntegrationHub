from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import FastAPI
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.payroll_api import PAYROLL_DIRECTORY, router as payroll_router


EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DEFAULT_STORE_PATH = Path(__file__).resolve().parents[1] / "data" / "checklists.json"
DEFAULT_AD_SCRIPT_PATH = (
    Path(__file__).resolve().parents[2] / "ops" / "scripts" / "ADProvisioning.ps1"
)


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


class HRPayloadBase(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def reject_empty_strings(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            raise ValueError("field must not be empty")
        return value


class OnboardEmployeePayload(HRPayloadBase):
    employee_name: str
    employee_email: str
    department: str
    start_date: date
    manager_name: str
    role_title: str

    @field_validator("employee_email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        if not EMAIL_PATTERN.match(value):
            raise ValueError("employee_email must be a valid email address")
        return value


class OffboardEmployeePayload(HRPayloadBase):
    employee_name: str
    employee_email: str
    department: str
    last_day: date

    @field_validator("employee_email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        if not EMAIL_PATTERN.match(value):
            raise ValueError("employee_email must be a valid email address")
        return value


class PayrollInquiryPayload(HRPayloadBase):
    employee_id: str
    inquiry_type: Literal["pay_stub", "benefits", "tax_info", "compensation"]


class HRExecutionError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ChecklistStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def append(self, record: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        records: list[dict[str, Any]] = []
        if self.path.exists():
            records = json.loads(self.path.read_text(encoding="utf-8"))
        records.append(record)
        self.path.write_text(json.dumps(records, indent=2), encoding="utf-8")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_store() -> ChecklistStore:
    return ChecklistStore(DEFAULT_STORE_PATH)


def get_ad_script_path() -> Path:
    return DEFAULT_AD_SCRIPT_PATH


def run_powershell_json(script_path: Path, args: list[str]) -> dict[str, Any]:
    executable = shutil.which("pwsh") or shutil.which("powershell") or "pwsh"
    command = [executable, "-File", str(script_path), *args]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise HRExecutionError(
            "powershell_error",
            result.stderr.strip() or "PowerShell execution failed",
        )
    try:
        return json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise HRExecutionError("invalid_script_output", "PowerShell script returned invalid JSON") from exc


def build_result(
    command: ModuleCommand,
    started_at: datetime,
    *,
    status: Literal["accepted", "completed", "failed", "manual_review"],
    external_refs: list[dict[str, Any]] | None = None,
    artifacts: list[dict[str, Any]] | None = None,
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


def persist_checklist(
    *,
    command: ModuleCommand,
    checklist_type: str,
    employee_email: str,
    artifacts: list[dict[str, Any]],
) -> str:
    checklist_id = str(uuid4())
    get_store().append(
        {
            "checklist_id": checklist_id,
            "command_id": command.command_id,
            "ticket_id": command.ticket_id,
            "correlation_id": command.correlation_id,
            "type": checklist_type,
            "employee_email": employee_email,
            "artifacts": artifacts,
            "created_at": utcnow().isoformat(),
        }
    )
    return checklist_id


def handle_onboard(command: ModuleCommand) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    payload = OnboardEmployeePayload.model_validate(command.payload)
    artifacts: list[dict[str, Any]] = [
        {"type": "checklist_item", "item": "email_account_creation", "status": "completed", "details": "Email account queued in mock directory."},
        {"type": "checklist_item", "item": "equipment_request", "status": "completed", "details": "Laptop and accessories requested from mock inventory."},
        {"type": "checklist_item", "item": "access_badge_request", "status": "completed", "details": "Badge request submitted to facilities."},
        {"type": "checklist_item", "item": "orientation_scheduling", "status": "completed", "details": f"Orientation scheduled for {payload.start_date.isoformat()}."},
    ]
    external_refs: list[dict[str, Any]] = []

    if command.dry_run:
        artifacts.insert(
            1,
            {
                "type": "checklist_item",
                "item": "ad_account_provisioning",
                "status": "planned",
                "details": "Dry run only. No AD action executed.",
            },
        )
        checklist_id = persist_checklist(
            command=command,
            checklist_type="onboarding",
            employee_email=payload.employee_email,
            artifacts=artifacts,
        )
        external_refs.append({"system": "hr_checklist", "reference": checklist_id})
        return "accepted", external_refs, artifacts

    ad_result = run_powershell_json(
        get_ad_script_path(),
        [
            "-Action",
            "Create",
            "-EmployeeName",
            payload.employee_name,
            "-EmployeeEmail",
            payload.employee_email,
            "-Department",
            payload.department,
        ],
    )
    artifacts.insert(
        1,
        {
            "type": "checklist_item",
            "item": "ad_account_provisioning",
            "status": ad_result.get("status", "completed"),
            "details": ad_result,
        },
    )
    checklist_id = persist_checklist(
        command=command,
        checklist_type="onboarding",
        employee_email=payload.employee_email,
        artifacts=artifacts,
    )
    external_refs.extend(
        [
            {"system": "hr_checklist", "reference": checklist_id},
            {
                "system": "mock_ad",
                "reference": ad_result.get("username", payload.employee_email.split("@", 1)[0]),
            },
        ]
    )
    return "completed", external_refs, artifacts


def handle_offboard(command: ModuleCommand) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    payload = OffboardEmployeePayload.model_validate(command.payload)
    artifacts: list[dict[str, Any]] = []
    external_refs: list[dict[str, Any]] = []

    if command.dry_run:
        artifacts.extend(
            [
                {"type": "checklist_item", "item": "ad_account_disable", "status": "planned", "details": "Dry run only. No AD action executed."},
                {"type": "checklist_item", "item": "email_access_revocation", "status": "planned", "details": "Dry run only. No mailbox revocation executed."},
                {"type": "checklist_item", "item": "physical_access_revocation", "status": "planned", "details": "Dry run only. No badge revocation executed."},
            ]
        )
        checklist_id = persist_checklist(
            command=command,
            checklist_type="offboarding",
            employee_email=payload.employee_email,
            artifacts=artifacts,
        )
        external_refs.append({"system": "hr_checklist", "reference": checklist_id})
        return "accepted", external_refs, artifacts

    ad_result = run_powershell_json(
        get_ad_script_path(),
        [
            "-Action",
            "Disable",
            "-EmployeeName",
            payload.employee_name,
            "-EmployeeEmail",
            payload.employee_email,
            "-Department",
            payload.department,
        ],
    )
    artifacts.extend(
        [
            {"type": "checklist_item", "item": "ad_account_disable", "status": ad_result.get("status", "disabled"), "details": ad_result},
            {"type": "checklist_item", "item": "email_access_revocation", "status": "completed", "details": f"Mailbox access revoked effective {payload.last_day.isoformat()}."},
            {"type": "checklist_item", "item": "physical_access_revocation", "status": "completed", "details": "Badge and shared access revoked in mock systems."},
        ]
    )
    checklist_id = persist_checklist(
        command=command,
        checklist_type="offboarding",
        employee_email=payload.employee_email,
        artifacts=artifacts,
    )
    external_refs.extend(
        [
            {"system": "hr_checklist", "reference": checklist_id},
            {
                "system": "mock_ad",
                "reference": ad_result.get("username", payload.employee_email.split("@", 1)[0]),
            },
        ]
    )
    return "completed", external_refs, artifacts


def handle_payroll_inquiry(command: ModuleCommand) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    payload = PayrollInquiryPayload.model_validate(command.payload)
    employee = PAYROLL_DIRECTORY.get(payload.employee_id)
    if employee is None:
        raise HRExecutionError("employee_not_found", f"No payroll record found for {payload.employee_id}")

    artifacts = [
        {"type": "payroll_profile", "employee_id": employee["employee_id"], "employee_name": employee["employee_name"], "department": employee["department"]},
        {"type": "compensation", "salary": employee["salary"], "currency": employee["currency"], "last_pay_date": employee["last_pay_date"]},
        {"type": "benefits", "summary": employee["benefits_summary"]},
        {"type": "payroll_inquiry", "inquiry_type": payload.inquiry_type, "pay_stubs": employee["pay_stubs"][:2]},
    ]
    external_refs = [{"system": "mock_payroll", "reference": payload.employee_id}]
    return "completed", external_refs, artifacts


def execute_domain_command(command: ModuleCommand) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    if command.action == "onboard_employee":
        return handle_onboard(command)
    if command.action == "offboard_employee":
        return handle_offboard(command)
    if command.action == "payroll_inquiry":
        return handle_payroll_inquiry(command)
    raise HRExecutionError("unsupported_action", f"Unsupported HR action: {command.action}")


app = FastAPI(title="Enterprise Integration Hub HR Module", version="0.2.0")
app.include_router(payroll_router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "hr-module", "version": "0.2.0"}


@app.post("/api/v1/commands", response_model=ModuleResult)
async def execute_command(command: ModuleCommand) -> ModuleResult:
    started_at = utcnow()
    try:
        status, external_refs, artifacts = execute_domain_command(command)
        return build_result(
            command,
            started_at,
            status=status,
            external_refs=external_refs,
            artifacts=artifacts,
        )
    except ValidationError as exc:
        return build_result(
            command,
            started_at,
            status="failed",
            error_code="validation_error",
            error_message=str(exc),
        )
    except HRExecutionError as exc:
        return build_result(
            command,
            started_at,
            status="failed",
            error_code=exc.code,
            error_message=exc.message,
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8001)
