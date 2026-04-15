# Enterprise Integration Hub

## Goals

- Build a demo-ready enterprise automation hub that ingests IT requests, classifies them, routes them through workflows, executes domain-specific actions, and exposes live operational reporting.
- Demonstrate cross-system integration across Python, Java, PowerShell, PostgreSQL, n8n, ServiceNow, and mocked HR/SAP systems without relying on production credentials or production data.
- Keep one canonical ticket lifecycle and one canonical audit trail even though multiple services participate in execution.

## Non-Goals

- No production SAP, payroll, finance, or HR connectivity in v1. Use sandbox or mock systems only.
- No multi-tenant portal, public self-service product, or enterprise-grade IAM rollout in v1.
- No email ingestion, chatbot intake, mobile app, or file attachment storage in v1.
- No autonomous destructive actions. Remediation is limited to allowlisted demo-safe operations.
- No model fine-tuning or separate vector database in v1.

## Scope Boundaries

- The FastAPI gateway is the system of record for tickets, audit events, SLA state, and external link state.
- n8n owns orchestration, retries, timers, notifications, and cross-service sequencing. It does not directly own business data.
- Domain modules are command executors. They do not write directly to canonical ticket tables.
- The dashboard is read-only and backed by reporting views or read APIs only.
- Manual review and approval actions happen through gateway operator endpoints, not through the dashboard UI.
- All state changes flow back through the gateway API so ticket history stays consistent.
- Only three intake sources are in scope for v1: web form, internal API, and ServiceNow sync.

## Constraints

- Local-first demo environment: Docker Compose for gateway, PostgreSQL, n8n, and supporting services; PowerShell runs on the Windows host.
- Synthetic or anonymized data only. Do not use real employee, payroll, or financial records.
- All service-to-service calls must be idempotent and correlation-aware.
- Secrets live in environment variables or n8n credentials only. Never commit secrets or hardcode tokens.
- Rule-based routing must remain available when the LLM is down or confidence is below threshold.
- Prefer the simplest working implementation that supports a credible enterprise demo.

## Architecture Overview

- Intake layer: web form, internal API, and ServiceNow webhook feed requests into the gateway.
- Gateway: validates payloads, assigns canonical identifiers, persists state, invokes AI classification, computes SLA deadlines, exposes APIs, and emits workflow dispatch events.
- AI layer: used for classification, routing assist, resolution summarization, and KB drafting suggestions. AI never bypasses policy checks.
- n8n: orchestrates long-running flows, domain execution, escalations, retries, and notifications.
- Domain modules:
  - HR module in Python for onboarding and payroll-related mock actions.
  - Finance module in Java for SAP-style purchase order and validation workflows.
  - Ops module in PowerShell for health checks and demo-safe remediation.
  - General support module in Python for ServiceNow sync helpers and KB retrieval.
- Reporting layer: PostgreSQL reporting views plus a Streamlit dashboard. Streamlit is fixed for v1 to avoid frontend scope creep.

## Ownership Rules

- Gateway owns canonical schemas, API contracts, validation, deduplication, audit logging, and SLA calculations.
- n8n owns workflow definitions and timing behavior, but every material workflow step must be reflected back as a gateway event.
- Modules own domain logic only inside their bounded action set. A module may call external systems but must return results through the canonical command/result contract.
- ServiceNow is treated as an external peer system, not the source of truth.

## Ticket Lifecycle

- Allowed statuses: `new`, `triaged`, `routed`, `in_progress`, `waiting_on_external`, `manual_review`, `resolved`, `closed`, `failed`.
- Standard progression: `new` -> `triaged` -> `routed` -> `in_progress`.
- `in_progress` may transition to `waiting_on_external`, `manual_review`, `resolved`, or `failed`.
- `waiting_on_external` may transition back to `in_progress`, or forward to `manual_review`, `resolved`, or `failed`.
- `resolved` can transition only to `closed`.
- `failed` cannot auto-close; it requires operator action or a new workflow run.

## Canonical Interfaces

### Ticket Intake Contract

Required fields:

- `source_system`
- `source_record_id`
- `idempotency_key`
- `correlation_id`
- `requester_name`
- `requester_email`
- `requester_department`
- `title`
- `description`
- `requested_service`

Optional fields:

- `priority_hint`
- `attachments_metadata[]`
- `external_refs[]`

Rules:

- `idempotency_key` must be unique per source system.
- `correlation_id` must stay stable across gateway, n8n, modules, and external syncs.
- Binary attachments are out of scope for v1. Only attachment metadata is stored.

### Module Command Contract

Every module action is invoked through a common envelope:

- `command_id`
- `ticket_id`
- `correlation_id`
- `module`
- `action`
- `requested_by`
- `attempt`
- `dry_run`
- `payload`

Every module response returns:

- `command_id`
- `status` (`accepted`, `completed`, `failed`, `manual_review`)
- `started_at`
- `finished_at`
- `duration_ms`
- `external_refs[]`
- `artifacts[]`
- `error_code`
- `error_message`

### Gateway to n8n Boundary

- Gateway dispatches workflow work with signed internal webhooks or authenticated API calls.
- n8n reports progress back through gateway event endpoints; it does not mutate ticket rows directly.
- Workflow retries must preserve the same `correlation_id` and increment `attempt`.

## Data Model

### `ticket`

- `id` (UUID)
- `tenant_key` (default `demo`, included now to avoid later schema regret)
- `source_system`
- `source_record_id`
- `idempotency_key`
- `correlation_id`
- `requester_name`
- `requester_email`
- `requester_employee_id` (nullable)
- `requester_department`
- `title`
- `description`
- `requested_service`
- `category`
- `subcategory`
- `priority`
- `classification_source` (`rule`, `ai`, `manual`)
- `severity_reason`
- `assigned_team`
- `assigned_module`
- `status` (must match the lifecycle states above)
- `manual_override` (boolean)
- `routing_policy_version`
- `resolution_code`
- `resolution_summary`
- `first_response_at`
- `response_due_at`
- `resolution_due_at`
- `resolved_at`
- `closed_at`
- `created_at`
- `updated_at`

### `ticket_event`

- `id`
- `ticket_id`
- `event_type`
- `actor_type`
- `actor_id`
- `correlation_id`
- `causation_id`
- `message`
- `payload_json`
- `visibility` (`internal`, `agent`, `external`)
- `created_at`

### `ai_decision`

- `id`
- `ticket_id`
- `decision_type` (`classification`, `routing_assist`, `summary`, `kb_draft`)
- `model_name`
- `prompt_version`
- `input_hash`
- `redacted_input`
- `output_json`
- `confidence`
- `accepted`
- `reviewed_by`
- `created_at`

### `workflow_run`

- `id`
- `ticket_id`
- `workflow_name`
- `status`
- `attempt`
- `started_at`
- `finished_at`
- `duration_ms`
- `error_code`
- `correlation_id`

### `module_execution`

- `id`
- `ticket_id`
- `command_id`
- `module`
- `action`
- `status`
- `attempt`
- `requested_by`
- `started_at`
- `finished_at`
- `duration_ms`
- `external_reference`
- `result_json`
- `error_code`

### `external_ticket_link`

- `id`
- `ticket_id`
- `system_name`
- `external_id`
- `direction`
- `sync_state`
- `remote_version`
- `last_sync_at`

### `sla_deadline`

- `ticket_id`
- `policy_version`
- `response_due_at`
- `resolution_due_at`
- `response_breached_at`
- `resolution_breached_at`
- `escalation_level`
- `last_evaluated_at`

### `knowledge_article`

- `id`
- `title`
- `summary`
- `body`
- `category`
- `source_ticket_id`
- `draft_status`
- `created_by`
- `published_at`
- `created_at`

### `system_health_check`

- `id`
- `hostname`
- `check_type`
- `status`
- `severity`
- `details_json`
- `observed_at`

## Compliance and Security

- Store only minimum necessary requester information for the demo.
- Redact secrets, tokens, payroll values, and sensitive free text before storing AI inputs or outputs.
- Retain audit data, workflow runs, and module executions; do not rely on ephemeral n8n execution history as the only audit source.
- Keep AI traces for debugging, but store redacted input plus hash, not raw unbounded prompt context.
- Use least-privilege service accounts for PowerShell actions and sandbox credentials for external systems.
- Require manual review for finance approvals, account disabling, or any action that could be considered destructive.
- Add retention defaults early: raw AI trace 30 days, health check detail 30 days, audit trail 90 days minimum for the demo dataset.

## Configuration Strategy

- Keep routing rules and SLA policies in version-controlled YAML under `config/`.
- Persist the applied routing and SLA policy versions with each ticket or SLA record so later behavior is explainable.
- Runtime config hot-reload is out of scope for v1; policy changes require restart or redeploy.

## Analytics and Instrumentation

Every service emits structured events with:

- `timestamp`
- `correlation_id`
- `ticket_id`
- `source_system`
- `module`
- `action`
- `status`
- `duration_ms`
- `attempt`
- `error_code`
- `ai_model`
- `prompt_version`

Dashboard metrics must include:

- intake volume by source and category
- classification confidence distribution
- manual override rate
- routing accuracy against final resolution category
- SLA response attainment and breach rate
- module success and failure rate
- retry count and workflow failure hotspots
- ServiceNow sync lag
- auto-remediation success rate

No separate analytics warehouse is needed in v1. Metrics should be derivable from canonical tables and reporting views.

## Auth Model

- `ingest_client`: authenticated caller for internal API submissions.
- `workflow_engine`: n8n identity used for workflow callbacks and dispatch.
- `module_service`: shared internal service role for HR, Finance, and General Support callbacks.
- `ops_runner`: restricted identity for PowerShell execution on the host.
- `dashboard_viewer`: read-only dashboard user.
- `support_operator`: can review tickets and approve manual-review steps.

Auth approach:

- Internal service calls use API keys or signed shared-secret headers in v1.
- ServiceNow uses instance credentials stored in n8n or environment configuration.
- Dashboard access is authenticated even in demo mode; no anonymous dashboard.
- Operator approval endpoints are authenticated separately from the read-only dashboard.

## Technology Choices

- Gateway: Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy, Alembic.
- Database: PostgreSQL 15.
- Workflow engine: n8n in Docker.
- HR and General Support modules: Python.
- Finance module: Java 17, Spring Boot 3.
- Ops module: PowerShell 7 with Pester tests.
- Dashboard: Streamlit.
- AI provider: Claude API behind a gateway abstraction so prompts and model choice are centralized.
- KB retrieval: PostgreSQL full-text search in v1; embeddings are deferred until justified by poor recall.

## Phase Plan

### Phase 1: Contracts and Foundations

- Freeze canonical ticket lifecycle, status model, schemas, and interface envelopes.
- Set up Docker Compose, PostgreSQL, Alembic migrations, config loading, and secret handling.
- Implement correlation IDs, idempotency, structured logging, and baseline auth between services.
- Create stub gateway, n8n workflow shell, and stub module endpoints before domain logic.

### Phase 2: Core Ticket Lifecycle

- Build ticket intake APIs and persistence.
- Implement rule-based classification, routing, audit event capture, and SLA deadline materialization.
- Wire gateway to n8n with signed callbacks and workflow run tracking.
- Add pytest coverage for intake, deduplication, routing, SLA, and audit behavior.

### Phase 3: AI and External System Integration

- Add AI classification with confidence threshold and deterministic fallback.
- Implement AI summary and KB draft generation behind reviewable outputs.
- Build ServiceNow sync with `external_ticket_link` state and idempotent upsert logic.
- Add integration tests for AI mocks and ServiceNow sync conflict handling.

### Phase 4: Domain Modules

- Build HR module actions and mock payroll workflows.
- Build Finance module SAP adapter and purchase-order validations.
- Build Ops module health checks and allowlisted remediation commands.
- Enforce the shared command/result contract across all modules.
- Add JUnit and Pester test suites plus module-level failure-path tests.

### Phase 5: Reporting, Notifications, and Hardening

- Implement escalation notifications and manual-review checkpoints.
- Build reporting views and Streamlit dashboard.
- Add failure injection, retry-path testing, and end-to-end demo data seeding.
- Review compliance, retention, logging, and recovery behavior before final demo sign-off.

## Definition of Done

- A request from web form, internal API, or ServiceNow is persisted exactly once with idempotency protection.
- Every ticket has correlation-linked audit events from intake through closure.
- Rule-based routing works without AI; AI can improve classification but cannot make the system unavailable.
- n8n orchestrates workflows without becoming the sole source of audit truth.
- All domain modules honor the common command/result contract and report results back to the gateway.
- SLA deadlines, breaches, and escalations are queryable from canonical tables.
- Dashboard shows live ticket status, SLA metrics, routing quality, and workflow/module health.
- Sensitive fields are redacted from logs and AI traces.
- pytest, JUnit, and Pester suites cover both happy paths and failure paths.
- A scripted end-to-end demo completes in under 5 minutes on a local environment.

## Session Stamp

- Session: S-20260406-0224-EIH1
- Scope: Harden PLAN.md into an execution-ready project blueprint
- Outcome:
  - Tightened data model, lifecycle rules, ownership boundaries, canonical interfaces, and delivery sequencing
  - Added compliance, auth, retention, config-versioning, and analytics requirements that were previously implicit or missing
