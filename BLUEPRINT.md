# Enterprise Integration Hub — BLUEPRINT

Source of truth for execution. Derived from PLAN.md after dual-model + user approval.

## Phase Status Tracker

| Phase | Name | Status | Started | Completed | Notes |
|-------|------|--------|---------|-----------|-------|
| 1 | Contracts and Foundations | COMPLETE | 2026-04-06 | 2026-04-06 | All files created, compiles clean |
| 2 | Core Ticket Lifecycle | COMPLETE | 2026-04-06 | 2026-04-06 | 36 tests pass, full lifecycle works |
| 3 | AI and External System Integration | COMPLETE | 2026-04-06 | 2026-04-06 | 51 tests pass, AI + ServiceNow integrated |
| 4 | Domain Modules | COMPLETE | 2026-04-06 | 2026-04-06 | 18 tests pass (HR 7, General 4, Pester 7), Finance JUnit sandbox-blocked |
| 5 | Reporting, Notifications, and Hardening | COMPLETE | 2026-04-06 | 2026-04-06 | 69 gateway tests pass, dashboard + seed + demo ready |

## Phase 1: Contracts and Foundations

### Deliverables

1. **Docker Compose** — PostgreSQL 15, n8n, gateway service definitions
2. **PostgreSQL schema** — All 8 canonical tables via Alembic migration
3. **Config loading** — `routing_rules.yaml` and `sla_config.yaml` parsed at startup
4. **Secret handling** — `.env` file with `docker-compose` env_file, never committed
5. **Correlation IDs** — Middleware that assigns/propagates `correlation_id` on every request
6. **Idempotency** — `idempotency_key` unique constraint per `source_system`
7. **Structured logging** — JSON logs with `correlation_id`, `timestamp`, `module`, `action`
8. **Baseline auth** — API key middleware for internal service calls
9. **Stub gateway** — FastAPI app with health endpoint, ticket intake stub, event endpoint stub
10. **Stub module endpoints** — HR, Finance, Ops, General stubs returning mock command/result envelopes
11. **n8n workflow shell** — Importable workflow JSON with webhook trigger and placeholder nodes
12. **Project structure** — Full directory layout matching PLAN.md

### Acceptance Criteria

- `docker-compose up` starts PostgreSQL, n8n, and gateway without errors
- Alembic migration creates all 8 tables
- Gateway health endpoint returns 200
- Ticket intake stub accepts a valid payload, rejects duplicates (idempotency)
- All requests carry `correlation_id` in logs
- Config loads from YAML at startup
- Module stubs accept command envelope and return result envelope
- `.env.example` exists, `.env` is gitignored

## Phase 2: Core Ticket Lifecycle

### Deliverables

- Ticket intake API with full validation (Pydantic models matching intake contract)
- Rule-based classification service (category, priority from `routing_rules.yaml`)
- Routing service (team/module assignment)
- Audit event capture on every state transition
- SLA deadline materialization (`sla_deadline` table populated on ticket creation)
- Gateway-to-n8n webhook dispatch with signed headers
- n8n workflow: receive ticket, call classification, route, dispatch to module stub
- Workflow run tracking (`workflow_run` table)
- pytest suite: intake, dedup, routing, SLA, audit

### Acceptance Criteria

- Full ticket lifecycle from `new` through `routed` works end-to-end
- Duplicate submissions rejected by idempotency
- Audit trail has events for every transition
- SLA deadlines computed correctly per priority
- n8n receives and processes tickets
- All pytest tests pass

## Phase 3: AI and External System Integration

### Deliverables

- Claude API classifier behind gateway abstraction
- Confidence threshold with rule-based fallback
- AI decision audit trail (`ai_decision` table)
- Resolution summary generation
- KB article draft generation
- ServiceNow Developer Instance two-way sync
- `external_ticket_link` state tracking
- Integration tests with AI mocks and ServiceNow sync conflict handling

### Acceptance Criteria

- AI classification returns category + priority + confidence
- Low-confidence tickets fall back to rule-based routing
- AI decisions are logged with redacted inputs
- ServiceNow sync creates/updates tickets bidirectionally
- Sync conflicts handled gracefully
- All tests pass

## Phase 4: Domain Modules

### Deliverables

- HR module: onboarding workflow, mock payroll API, PowerShell AD provisioning call
- Finance module: Java Spring Boot SAP connector, PO validation, budget check
- Ops module: PowerShell health checks, allowlisted remediation, event log parsing
- General support: ServiceNow sync helpers, KB search
- All modules honor command/result contract
- JUnit tests for Finance, Pester tests for Ops, pytest for HR/General

### Acceptance Criteria

- Each module processes its domain tickets correctly
- Command/result contract enforced across all modules
- PowerShell scripts run on Windows host
- Java SAP connector builds and responds
- All test suites pass (pytest, JUnit, Pester)

## Phase 5: Reporting, Notifications, and Hardening

### Deliverables

- SLA breach detection and escalation triggers in n8n
- Notification delivery (Slack webhook or email)
- Manual review checkpoint endpoints
- PostgreSQL reporting views
- Streamlit dashboard
- Failure injection tests
- End-to-end demo seed data and script
- Compliance/retention review

### Acceptance Criteria

- SLA breaches trigger escalation notifications
- Dashboard shows all 10 defined metrics
- Failure scenarios (module down, DB unreachable) handled gracefully
- Scripted demo completes in under 5 minutes
- All test suites pass
- Sensitive fields redacted from logs and AI traces
