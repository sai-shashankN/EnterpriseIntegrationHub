# Phase 2: Core Ticket Lifecycle

You are building the core ticket lifecycle for the Enterprise Integration Hub. Phase 1 is complete — the project skeleton, Docker Compose, all 9 SQLAlchemy models, Pydantic schemas, config loading, correlation middleware, API key auth, and stub routes are in place.

Read PLAN.md for the canonical contracts and lifecycle rules. Read the existing code in `gateway/` to understand what's already built.

This phase adds real business logic: classification, routing, SLA, audit events, and n8n integration. No AI yet — that's Phase 3. Everything here is rule-based.

## What to Build

### 1. Classification Service (`gateway/app/services/classifier.py`)

Rule-based classifier that takes a ticket's `title`, `description`, `requested_service`, and `requester_department` and returns:
- `category` (string)
- `subcategory` (string or null)
- `priority` (P1-P4)
- `classification_source` = "rule"

Logic:
- Match against `routing_rules.yaml` categories using keyword matching on title + description.
- Keywords per category:
  - `access_request`: "access", "permission", "credentials", "login", "password reset"
  - `onboarding`: "onboarding", "new hire", "new employee", "first day"
  - `payroll_inquiry`: "payroll", "salary", "pay stub", "compensation", "benefits"
  - `sap_issue`: "sap", "erp", "transaction code", "t-code"
  - `purchase_order`: "purchase order", "PO", "procurement", "requisition"
  - `budget_validation`: "budget", "cost center", "funding", "approval limit"
  - `server_issue`: "server", "down", "outage", "unreachable", "503", "500"
  - `disk_space`: "disk", "storage", "capacity", "disk full", "low space"
  - `service_restart`: "restart", "hung", "frozen", "not responding", "service failed"
- If no keyword match, category = None (will be handled by AI in Phase 3 or default routing).
- Priority assignment:
  - If title or description contains "urgent", "critical", "production down", "P1" -> P1
  - If contains "high priority", "important", "P2" -> P2
  - If contains "low priority", "minor", "P4" -> P4
  - Default -> P3
- Return a typed dataclass/model with the results.

### 2. Routing Service (`gateway/app/services/router.py`)

Takes classification results and returns routing assignment:
- `assigned_team`
- `assigned_module`

Logic:
- Look up category in `routing_rules.yaml` rules list.
- If found, use the configured `route_to_team` and `route_to_module`.
- If not found, use the `default` routing config (`general_support` / `general`).
- Store the `routing_policy_version` from the config version field.

### 3. SLA Service (`gateway/app/services/sla.py`)

Takes a ticket's priority and creation time and materializes SLA deadlines:
- Look up priority in `sla_config.yaml`.
- Calculate `response_due_at` = created_at + response_minutes
- Calculate `resolution_due_at` = created_at + resolution_minutes
- Create a `SLADeadline` record in the database linked to the ticket.
- Store the `policy_version` from the config version field.

### 4. Audit Event Service (`gateway/app/services/audit.py`)

Create a service that records `ticket_event` entries. Every state change must be logged.

Function signature:
```python
async def record_event(
    session: AsyncSession,
    ticket_id: UUID,
    event_type: str,
    message: str,
    actor_type: str = "system",
    actor_id: str = "gateway",
    correlation_id: str | None = None,
    causation_id: str | None = None,
    payload: dict | None = None,
    visibility: str = "internal",
) -> TicketEvent:
```

Event types to support:
- `ticket.created`
- `ticket.classified`
- `ticket.routed`
- `ticket.status_changed`
- `ticket.sla_set`
- `ticket.escalated`
- `ticket.comment`

### 5. Update Ticket Intake Route (`gateway/app/routes/tickets.py`)

Enhance the existing `POST /api/v1/tickets` to:
1. Create the ticket (already done)
2. Record a `ticket.created` audit event
3. Run classification -> update ticket fields (category, subcategory, priority, classification_source)
4. Record a `ticket.classified` audit event
5. Run routing -> update ticket fields (assigned_team, assigned_module, routing_policy_version)
6. Record a `ticket.routed` audit event
7. Update ticket status to `triaged` then `routed`
8. Record `ticket.status_changed` events for each transition
9. Materialize SLA deadlines
10. Record a `ticket.sla_set` audit event
11. Dispatch to n8n webhook (async, fire-and-forget via httpx)
12. Return the fully populated ticket

All of this should happen within a single request. Use a single DB session/transaction.

### 6. Add List Tickets Route (`gateway/app/routes/tickets.py`)

`GET /api/v1/tickets` with query parameters:
- `status` (optional, filter by status)
- `assigned_team` (optional, filter by team)
- `priority` (optional, filter by priority)
- `limit` (default 50, max 200)
- `offset` (default 0)

Returns a list of `TicketResponse` objects. Requires API key auth.

### 7. Add Ticket Events Route (`gateway/app/routes/events.py`)

Enhance `GET /api/v1/tickets/{ticket_id}/events`:
- Return all events for a ticket, ordered by `created_at` ascending.
- Requires API key auth.

### 8. n8n Webhook Dispatch (`gateway/app/services/n8n_dispatcher.py`)

Fire-and-forget HTTP POST to n8n webhook URL when a ticket is routed:
- Use `httpx.AsyncClient` for the POST
- Payload: `{"ticket_id": str, "correlation_id": str, "category": str, "priority": str, "assigned_module": str}`
- URL from settings: `N8N_WEBHOOK_URL` environment variable
- Log success/failure but do NOT block the ticket creation on n8n availability
- Include `X-Correlation-ID` header
- Create a `workflow_run` record with status `dispatched`

### 9. Workflow Run Tracking

Add to settings: `N8N_WEBHOOK_URL` (default: `http://localhost:5678/webhook/ticket-processing`)

When dispatching to n8n:
- Create a `workflow_run` record with `workflow_name="ticket_processing"`, `status="dispatched"`, `attempt=1`
- Record a `ticket.workflow_dispatched` audit event

Add a callback endpoint for n8n to report back:
`POST /api/v1/workflows/{workflow_run_id}/callback`
- Accepts `status` (completed, failed), `error_code`, `error_message`
- Updates the `workflow_run` record
- Records an audit event

### 10. Tests (`gateway/tests/`)

Create the following test files:

**`gateway/tests/test_classifier.py`**:
- Test keyword matching for each category
- Test priority assignment (P1 for urgent, P3 default, P4 for low)
- Test unclassifiable input returns None category

**`gateway/tests/test_router.py`**:
- Test each category routes to correct team/module
- Test unknown category routes to default

**`gateway/tests/test_sla.py`**:
- Test SLA deadline calculation for each priority
- Test policy version is stored

**`gateway/tests/test_tickets.py`**:
- Test full ticket creation lifecycle (create -> classify -> route -> SLA)
- Test idempotency (duplicate rejected with 409)
- Test get ticket by ID (200 and 404)
- Test list tickets with filters
- Test audit events are created for each step

**`gateway/tests/test_events.py`**:
- Test event creation
- Test listing events for a ticket

All tests should use the async fixtures from `conftest.py`. Mock the n8n dispatcher (don't make real HTTP calls in tests). Use SQLite in-memory or a test PostgreSQL instance.

### 11. Update conftest.py

Enhance `gateway/tests/conftest.py` to:
- Create an async test database (SQLite with aiosqlite, or override the session)
- Provide a `test_client` fixture using `httpx.AsyncClient` with the app
- Provide a `db_session` fixture
- Set up test API key
- Load test config (routing rules + SLA config)
- Auto-create tables before tests, drop after

## Constraints

- All classification and routing is rule-based. No AI calls.
- Async SQLAlchemy throughout.
- Pydantic v2 style.
- Do NOT start uvicorn or any server process.
- Do NOT run `pip install`.
- Do NOT modify files outside `gateway/` and `config/` directories.
- All audit events must include `correlation_id`.
- SLA deadlines must use timezone-aware UTC datetimes.

## Acceptance Criteria

- Full ticket lifecycle: create -> classify -> route -> SLA materialization works end-to-end
- Every state transition has an audit event in `ticket_event` table
- Classification correctly maps keywords to categories
- Routing correctly maps categories to teams/modules from YAML config
- SLA deadlines correctly calculated per priority
- Duplicate submissions rejected (409)
- List tickets with filters works
- Event history retrievable per ticket
- n8n dispatch is fire-and-forget (does not block or fail ticket creation)
- Workflow run tracked in DB
- All pytest tests pass
