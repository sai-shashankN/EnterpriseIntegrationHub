# Phase 1: Contracts and Foundations

You are building the foundation for the Enterprise Integration Hub. Read PLAN.md for full context. This phase sets up the project structure, infrastructure, schemas, and stubs. No business logic yet — just the skeleton that all future phases build on.

## What to Build

### 1. Project Structure

Create the full directory layout:

```
EnterpriseIntegrationHub/
├── docker-compose.yml
├── .env.example
├── .gitignore
├── config/
│   ├── routing_rules.yaml
│   └── sla_config.yaml
├── gateway/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── auth.py
│   │   ├── logging_config.py
│   │   ├── middleware.py
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── ticket.py
│   │   │   ├── event.py
│   │   │   ├── ai_decision.py
│   │   │   ├── workflow.py
│   │   │   ├── module_execution.py
│   │   │   ├── external_link.py
│   │   │   ├── sla.py
│   │   │   ├── knowledge.py
│   │   │   └── health_check.py
│   │   ├── schemas/
│   │   │   ├── __init__.py
│   │   │   ├── ticket.py
│   │   │   ├── event.py
│   │   │   ├── command.py
│   │   │   └── common.py
│   │   ├── routes/
│   │   │   ├── __init__.py
│   │   │   ├── health.py
│   │   │   ├── tickets.py
│   │   │   └── events.py
│   │   ├── services/
│   │   │   └── __init__.py
│   │   └── db/
│   │       ├── __init__.py
│   │       ├── session.py
│   │       └── base.py
│   └── tests/
│       ├── __init__.py
│       ├── conftest.py
│       └── test_health.py
├── modules/
│   ├── hr/
│   │   ├── app/
│   │   │   ├── __init__.py
│   │   │   └── main.py
│   │   └── tests/
│   │       └── __init__.py
│   ├── finance/
│   │   ├── src/main/java/com/hub/finance/
│   │   │   ├── FinanceModuleApp.java
│   │   │   └── controller/
│   │   │       └── CommandController.java
│   │   ├── src/test/java/com/hub/finance/
│   │   │   └── FinanceModuleAppTest.java
│   │   ├── pom.xml
│   │   └── Dockerfile
│   ├── ops/
│   │   ├── scripts/
│   │   │   └── HealthCheck.ps1
│   │   └── tests/
│   │       └── HealthCheck.Tests.ps1
│   └── general/
│       ├── app/
│       │   ├── __init__.py
│       │   └── main.py
│       └── tests/
│           └── __init__.py
├── dashboard/
│   ├── app.py
│   └── requirements.txt
└── scripts/
    └── seed_data.py
```

### 2. Docker Compose (`docker-compose.yml`)

Services:
- **postgres**: PostgreSQL 15, port 5432, volume for data persistence, health check
- **n8n**: n8n latest, port 5678, depends on postgres, basic auth via env vars
- **gateway**: Build from `gateway/Dockerfile`, port 8000, depends on postgres, env_file `.env`

### 3. Environment and Secrets

`.env.example` with all required variables (no real values):
```
POSTGRES_USER=hub
POSTGRES_PASSWORD=changeme
POSTGRES_DB=enterprise_hub
DATABASE_URL=postgresql+asyncpg://hub:changeme@localhost:5432/enterprise_hub
API_KEY=changeme
N8N_BASIC_AUTH_USER=admin
N8N_BASIC_AUTH_PASSWORD=changeme
ANTHROPIC_API_KEY=sk-ant-xxx
```

`.gitignore`: `.env`, `__pycache__`, `.pytest_cache`, `*.pyc`, `alembic/versions/*.pyc`, `node_modules`, `.venv`, `target/`, `*.class`

### 4. Config Files

`config/routing_rules.yaml`:
```yaml
version: "1.0"
rules:
  - category: "access_request"
    department: "HR"
    route_to_team: "hr_it"
    route_to_module: "hr"
  - category: "onboarding"
    route_to_team: "hr_it"
    route_to_module: "hr"
  - category: "payroll_inquiry"
    route_to_team: "hr_it"
    route_to_module: "hr"
  - category: "sap_issue"
    route_to_team: "finance_it"
    route_to_module: "finance"
  - category: "purchase_order"
    route_to_team: "finance_it"
    route_to_module: "finance"
  - category: "budget_validation"
    route_to_team: "finance_it"
    route_to_module: "finance"
  - category: "server_issue"
    route_to_team: "ops_it"
    route_to_module: "ops"
  - category: "disk_space"
    route_to_team: "ops_it"
    route_to_module: "ops"
  - category: "service_restart"
    route_to_team: "ops_it"
    route_to_module: "ops"
default:
  route_to_team: "general_support"
  route_to_module: "general"
  use_ai_routing: true
```

`config/sla_config.yaml`:
```yaml
version: "1.0"
policies:
  P1:
    response_minutes: 15
    resolution_minutes: 120
    escalation_target: "ops_manager"
  P2:
    response_minutes: 60
    resolution_minutes: 480
    escalation_target: "team_lead"
  P3:
    response_minutes: 240
    resolution_minutes: 1440
    escalation_target: "team_lead"
  P4:
    response_minutes: 1440
    resolution_minutes: 4320
    escalation_target: "none"
```

### 5. Gateway Application

**`gateway/requirements.txt`**:
```
fastapi>=0.110.0
uvicorn[standard]>=0.27.0
sqlalchemy[asyncio]>=2.0.25
asyncpg>=0.29.0
alembic>=1.13.0
pydantic>=2.5.0
pydantic-settings>=2.1.0
pyyaml>=6.0
python-dotenv>=1.0.0
httpx>=0.26.0
```

**`gateway/Dockerfile`**: Python 3.11-slim, install requirements, copy app, run uvicorn on 0.0.0.0:8000.

**`gateway/app/config.py`**: Load settings from env vars using pydantic-settings. Load routing_rules.yaml and sla_config.yaml at startup. Expose as typed dataclasses/models.

**`gateway/app/logging_config.py`**: Configure structlog or stdlib JSON logging. Every log entry includes `timestamp`, `correlation_id`, `module`, `action`.

**`gateway/app/middleware.py`**:
- `CorrelationMiddleware`: If request has `X-Correlation-ID` header, use it. Otherwise generate a UUID. Attach to request state and include in response headers.
- Attach correlation_id to all log context for the request.

**`gateway/app/auth.py`**:
- `APIKeyAuth` dependency: check `X-API-Key` header against configured API_KEY. Return 401 if missing/wrong.
- For health endpoint: no auth required.

**`gateway/app/models/`**: SQLAlchemy ORM models for all 8 tables from PLAN.md:
- `ticket` — all fields from PLAN.md data model
- `ticket_event` — all fields
- `ai_decision` — all fields
- `workflow_run` — all fields
- `module_execution` — all fields
- `external_ticket_link` — all fields
- `sla_deadline` — all fields
- `knowledge_article` — all fields
- `system_health_check` — all fields

Use UUID primary keys. Use proper column types (DateTime, JSON, Boolean, Enum where appropriate). Add indexes on `ticket.correlation_id`, `ticket.idempotency_key + source_system` (unique), `ticket.status`, `ticket_event.ticket_id`.

**`gateway/app/schemas/`**: Pydantic v2 schemas:
- `ticket.py`: `TicketIntakeRequest` (matching intake contract from PLAN.md), `TicketResponse`
- `event.py`: `EventCreate`, `EventResponse`
- `command.py`: `ModuleCommand`, `ModuleResult` (matching module command contract from PLAN.md)
- `common.py`: `HealthResponse`, `ErrorResponse`

**`gateway/app/routes/health.py`**:
- `GET /health` — returns `{"status": "ok", "service": "gateway", "version": "0.1.0"}`

**`gateway/app/routes/tickets.py`**:
- `POST /api/v1/tickets` — stub: validate intake request via Pydantic, check idempotency (return 409 if duplicate), persist to DB, return ticket with generated UUID and `new` status. Requires API key auth.
- `GET /api/v1/tickets/{ticket_id}` — stub: fetch ticket by ID, return 404 if not found.

**`gateway/app/routes/events.py`**:
- `POST /api/v1/tickets/{ticket_id}/events` — stub: accept event payload, persist to `ticket_event` table, return 201.

**`gateway/app/db/session.py`**: Async SQLAlchemy engine and session factory from DATABASE_URL.

**`gateway/app/db/base.py`**: Declarative base, import all models.

**`gateway/app/main.py`**: FastAPI app with:
- lifespan handler that loads config on startup
- include routers (health, tickets, events)
- add CorrelationMiddleware
- structured logging configured

### 6. Alembic Setup

- `alembic.ini` pointing to `gateway/alembic/`
- `alembic/env.py` configured for async with SQLAlchemy
- Initial migration creating all 8 tables

### 7. Module Stubs

Each module stub is a minimal FastAPI app (for Python modules) or Spring Boot app (for Java) that:
- Accepts a POST matching the Module Command Contract
- Returns a mock Module Result with `status: "completed"`
- Has a health endpoint

**HR module** (`modules/hr/app/main.py`): FastAPI, port 8001
**General module** (`modules/general/app/main.py`): FastAPI, port 8004
**Finance module** (`modules/finance/`): Spring Boot, port 8002, minimal `CommandController` that accepts POST and returns mock result
**Ops module** (`modules/ops/scripts/HealthCheck.ps1`): Basic PowerShell script that returns system info (hostname, OS, disk, memory)

### 8. n8n Workflow Shell

Create `n8n/workflows/ticket_processing.json` — an exportable n8n workflow with:
- Webhook trigger node (receives ticket events from gateway)
- Placeholder switch node (route by category)
- Placeholder HTTP request nodes (one per module)
- Placeholder response node

### 9. Dashboard Stub

`dashboard/app.py`: Minimal Streamlit app showing "Enterprise Integration Hub — Dashboard coming in Phase 5"
`dashboard/requirements.txt`: `streamlit>=1.30.0`, `psycopg2-binary>=2.9.9`

### 10. Tests

`gateway/tests/conftest.py`: Async test fixtures with TestClient and in-memory or test database
`gateway/tests/test_health.py`: Test that `GET /health` returns 200 and expected payload

## Constraints

- Use async SQLAlchemy throughout the gateway.
- All Pydantic models must be v2 style (model_config, not class Config).
- Do NOT start uvicorn or any server process. Only create the code files.
- Do NOT run `pip install` or `npm install`.
- Follow the exact field names from PLAN.md data model.
- Every file must have proper imports and be syntactically valid Python/Java/YAML.

## Acceptance Criteria

- All files listed above exist and are syntactically valid
- SQLAlchemy models match the 8-table data model from PLAN.md exactly
- Pydantic schemas match the canonical interface contracts from PLAN.md
- Docker Compose defines postgres, n8n, and gateway services
- Config files are parseable YAML
- Correlation middleware generates/propagates UUIDs
- Auth middleware checks API key
- Ticket intake stub validates and persists (idempotency enforced)
- Module stubs accept command contract and return result contract
- Gateway tests are runnable with pytest
