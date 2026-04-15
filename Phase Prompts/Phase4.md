# Phase 4: Domain Modules

You are building the four domain modules for the Enterprise Integration Hub. Phases 1-3 are complete: project skeleton, core ticket lifecycle (classification, routing, SLA, audit), AI integration (Claude API classifier, summarizer, KB drafter), and ServiceNow two-way sync.

Read PLAN.md for canonical contracts. Read existing code — especially:
- `gateway/app/schemas/command.py` — ModuleCommand and ModuleResult schemas
- `modules/hr/app/main.py` — HR stub (Phase 1)
- `modules/general/app/main.py` — General stub (Phase 1)
- `modules/finance/src/main/java/com/hub/finance/controller/CommandController.java` — Finance stub (Phase 1)
- `modules/ops/scripts/HealthCheck.ps1` — Ops stub (Phase 1)

This phase replaces stubs with real domain logic. Each module honors the Module Command/Result Contract.

## Module Command Contract (reminder)

Every module action is invoked through:
```json
{
    "command_id": "uuid",
    "ticket_id": "uuid",
    "correlation_id": "string",
    "module": "hr|finance|ops|general",
    "action": "action_name",
    "requested_by": "string",
    "attempt": 1,
    "dry_run": false,
    "payload": {}
}
```

Every module responds:
```json
{
    "command_id": "uuid",
    "status": "completed|failed|manual_review|accepted",
    "started_at": "iso8601",
    "finished_at": "iso8601",
    "duration_ms": 123,
    "external_refs": [],
    "artifacts": [],
    "error_code": null,
    "error_message": null
}
```

## What to Build

### 1. HR Module (`modules/hr/`) — Python FastAPI, port 8001

Replace the stub with a real module supporting these actions:

#### Action: `onboard_employee`
Payload:
```json
{
    "employee_name": "string",
    "employee_email": "string",
    "department": "string",
    "start_date": "YYYY-MM-DD",
    "manager_name": "string",
    "role_title": "string"
}
```
Logic:
1. Validate all required fields.
2. Create an onboarding checklist record in memory (or a local SQLite/JSON file):
   - Email account creation (mock)
   - AD account provisioning — **call PowerShell script** `modules/ops/scripts/ADProvisioning.ps1` via subprocess
   - Equipment request (mock)
   - Access badge request (mock)
   - Orientation scheduling (mock)
3. Return result with artifacts listing each checklist item and its status.

#### Action: `offboard_employee`
Payload:
```json
{
    "employee_name": "string",
    "employee_email": "string",
    "department": "string",
    "last_day": "YYYY-MM-DD"
}
```
Logic:
1. Mock disable AD account (call PowerShell `ADProvisioning.ps1 -Action Disable`).
2. Mock revoke email/access.
3. Return checklist.

#### Action: `payroll_inquiry`
Payload:
```json
{
    "employee_id": "string",
    "inquiry_type": "pay_stub|benefits|tax_info|compensation"
}
```
Logic:
1. Return mock payroll data from a hardcoded dataset (3-5 mock employees).
2. Include mock salary, benefits summary, and last pay date.

#### Mock Payroll API
Add `modules/hr/app/payroll_api.py`:
- `GET /api/v1/payroll/employees` — list mock employees
- `GET /api/v1/payroll/employees/{employee_id}` — get mock employee payroll data
- `GET /api/v1/payroll/employees/{employee_id}/pay-stubs` — get mock pay stubs

Hardcode 5 mock employees with realistic data (names, departments, salary ranges, benefits).

#### HR Tests (`modules/hr/tests/`)
- `test_onboard.py`: Test onboarding creates checklist, calls AD provisioning
- `test_offboard.py`: Test offboarding disables account
- `test_payroll.py`: Test payroll inquiry returns mock data
- `test_payroll_api.py`: Test payroll REST endpoints

### 2. Finance Module (`modules/finance/`) — Java Spring Boot, port 8002

Replace the stub CommandController with real domain logic.

#### Action: `validate_purchase_order`
Request payload field in the command:
```json
{
    "po_number": "string",
    "vendor_name": "string",
    "amount": 12345.67,
    "currency": "USD",
    "cost_center": "string",
    "requested_by": "string"
}
```
Logic:
1. Validate PO fields (non-null, amount > 0, currency in allowed list).
2. Check against mock budget data: each cost center has a budget limit.
3. If amount <= remaining budget: approve, return `status: "completed"`.
4. If amount > remaining budget: return `status: "manual_review"` with reason.
5. Return external_refs with mock SAP document number.

#### Action: `check_budget`
Payload:
```json
{
    "cost_center": "string"
}
```
Logic: Return current budget, spent, remaining for the cost center from mock data.

#### Action: `sap_lookup`
Payload:
```json
{
    "transaction_code": "string",
    "document_number": "string"
}
```
Logic: Return mock SAP document details (status, dates, amounts).

#### Mock SAP Data
Create `modules/finance/src/main/java/com/hub/finance/service/SapMockService.java`:
- Hardcoded mock data for 5 cost centers with budgets.
- Hardcoded mock SAP documents.
- Budget validation logic.

#### Finance Tests (`modules/finance/src/test/java/com/hub/finance/`)
- `CommandControllerTest.java`: Test all three actions via MockMvc.
- `SapMockServiceTest.java`: Test budget validation, PO approval/rejection.

Update `pom.xml` to include spring-boot-starter-test dependency if not already present.

### 3. Ops Module (`modules/ops/`) — PowerShell 7

Replace the single HealthCheck.ps1 stub with a full ops toolkit.

#### `modules/ops/scripts/HealthCheck.ps1`
Enhanced version:
- CPU usage (Get-CimInstance Win32_Processor)
- Memory usage (total, free, percentage)
- Disk space per drive (size, free, percentage)
- Top 5 processes by memory
- Key Windows services status (check: wuauserv, Spooler, W32Time, EventLog)
- Output as structured JSON

#### `modules/ops/scripts/Remediate.ps1`
Allowlisted remediation actions:
```powershell
param(
    [Parameter(Mandatory)]
    [ValidateSet("restart_service", "clear_temp", "flush_dns", "restart_spooler")]
    [string]$Action,

    [string]$ServiceName
)
```
Logic:
- `restart_service`: Restart a named Windows service (validate against allowlist: Spooler, W32Time, wuauserv)
- `clear_temp`: Remove files from $env:TEMP older than 7 days
- `flush_dns`: Run `Clear-DnsClientCache`
- `restart_spooler`: Restart Print Spooler service
- Return JSON result with action taken, success/failure, and details.
- **NEVER allow arbitrary service names or commands.** Hardcode the allowlist.

#### `modules/ops/scripts/EventLogParser.ps1`
```powershell
param(
    [string]$LogName = "System",
    [int]$MaxEvents = 50,
    [string]$Level = "Error"
)
```
Logic:
- Query Windows Event Log using `Get-WinEvent`.
- Filter by level (Error, Warning, Critical).
- Return JSON array of events (TimeCreated, Id, Level, Message, ProviderName).

#### `modules/ops/scripts/Inventory.ps1`
System inventory collection:
- Hostname, OS version, build number
- CPU model, cores, speed
- RAM total
- Disk drives with model and capacity
- Network adapters with IP addresses
- Installed hotfixes (last 10)
- Output as structured JSON

#### `modules/ops/scripts/ADProvisioning.ps1`
Mock AD provisioning for HR module integration:
```powershell
param(
    [Parameter(Mandatory)]
    [ValidateSet("Create", "Disable")]
    [string]$Action,

    [Parameter(Mandatory)]
    [string]$EmployeeName,

    [Parameter(Mandatory)]
    [string]$EmployeeEmail,

    [string]$Department = "General"
)
```
Logic:
- `Create`: Mock creating an AD user. Generate a username from the name. Return JSON with username, email, department, OU, and "created" status.
- `Disable`: Mock disabling an AD user. Return JSON with username and "disabled" status.
- Do NOT actually call Active Directory cmdlets. This is a simulation.

#### Ops Module API Wrapper (`modules/ops/api/`)
Create a small Python FastAPI wrapper (port 8003) that:
- Accepts Module Command Contract POST at `/api/v1/commands`
- Maps `action` to the correct PowerShell script
- Executes via `subprocess.run(["pwsh", "-File", script_path, ...args], capture_output=True)`
- Parses JSON output from PowerShell
- Returns Module Result Contract
- Has a `/health` endpoint

Actions mapping:
- `health_check` -> HealthCheck.ps1
- `remediate` -> Remediate.ps1 with `-Action` from payload
- `parse_event_log` -> EventLogParser.ps1 with params from payload
- `inventory` -> Inventory.ps1
- `ad_provision` -> ADProvisioning.ps1 with params from payload

Create `modules/ops/api/main.py`, `modules/ops/api/requirements.txt`.

#### Ops Pester Tests (`modules/ops/tests/`)
- `HealthCheck.Tests.ps1`: Test output is valid JSON with expected keys
- `ADProvisioning.Tests.ps1`: Test Create and Disable actions return expected JSON
- `Remediate.Tests.ps1`: Test valid actions return success, invalid actions are rejected
- `EventLogParser.Tests.ps1`: Test output structure
- `Inventory.Tests.ps1`: Test output contains hostname and OS info

### 4. General Support Module (`modules/general/`) — Python FastAPI, port 8004

Replace the stub with real logic.

#### Action: `search_kb`
Payload:
```json
{
    "query": "string",
    "max_results": 5
}
```
Logic:
- Search `knowledge_article` table via PostgreSQL full-text search (or ILIKE for v1).
- Return matching articles with title, summary, category, relevance score.
- Connects to the gateway database (shared PostgreSQL).

#### Action: `suggest_resolution`
Payload:
```json
{
    "ticket_title": "string",
    "ticket_description": "string",
    "ticket_category": "string"
}
```
Logic:
- Search past resolved tickets with similar category.
- Return top 3 matches with their resolution_summary.
- Uses gateway database.

#### Action: `servicenow_lookup`
Payload:
```json
{
    "incident_number": "string"
}
```
Logic:
- Look up external_ticket_link by remote_version (ServiceNow incident number).
- Return local ticket info + sync state.

#### General Tests (`modules/general/tests/`)
- `test_kb_search.py`: Test KB search returns results (seed test KB articles).
- `test_suggest_resolution.py`: Test suggestion returns past resolved tickets.
- `test_servicenow_lookup.py`: Test lookup finds linked tickets.

### 5. Docker Updates

Update `docker-compose.yml` to add module services:
- `hr-module`: Build from modules/hr, port 8001, depends on postgres
- `finance-module`: Build from modules/finance, port 8002
- `ops-api`: Build from modules/ops/api, port 8003 (PowerShell runs on host)
- `general-module`: Build from modules/general, port 8004, depends on postgres

Add Dockerfiles:
- `modules/hr/Dockerfile` (Python 3.11-slim)
- `modules/hr/requirements.txt` (fastapi, uvicorn, httpx)
- `modules/general/Dockerfile` (Python 3.11-slim)
- `modules/general/requirements.txt` (fastapi, uvicorn, sqlalchemy, asyncpg, httpx)
- `modules/ops/api/Dockerfile` (Python 3.11 with PowerShell 7 installed)

## Constraints

- All modules MUST honor the Module Command/Result Contract exactly.
- PowerShell scripts must output valid JSON only.
- Remediation scripts MUST use allowlists. No arbitrary command execution.
- Mock data should be realistic but clearly synthetic.
- Do NOT start any servers.
- Do NOT run pip install, npm install, or mvn install.
- Do NOT modify gateway code — only module code and docker-compose.yml.
- Java code must compile with JDK 17.
- PowerShell scripts must be compatible with PowerShell 7.

## Acceptance Criteria

- HR module processes onboarding, offboarding, and payroll inquiry actions
- HR module calls PowerShell AD provisioning via subprocess
- Finance module validates POs against mock budget data
- Finance module does SAP lookups against mock data
- Ops PowerShell scripts output valid JSON
- Ops scripts use allowlisted actions only
- Ops API wrapper translates commands to PowerShell calls
- General module searches KB articles and suggests resolutions
- All modules return Module Result Contract responses
- Docker Compose includes all module services
- pytest tests pass for HR and General modules
- JUnit tests pass for Finance module
- Pester tests pass for Ops scripts
