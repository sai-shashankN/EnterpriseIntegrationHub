# Phase 3: AI and External System Integration

You are building AI classification and ServiceNow integration for the Enterprise Integration Hub. Phase 1 (skeleton) and Phase 2 (core ticket lifecycle with rule-based classification, routing, SLA, audit, n8n dispatch, tests) are complete.

Read PLAN.md for canonical contracts. Read existing code in `gateway/` to understand what's built. Key files:
- `gateway/app/services/classifier.py` — rule-based classifier (Phase 2)
- `gateway/app/services/router.py` — rule-based router (Phase 2)
- `gateway/app/services/audit.py` — audit event service
- `gateway/app/services/sla.py` — SLA materialization
- `gateway/app/services/n8n_dispatcher.py` — workflow dispatch
- `gateway/app/routes/tickets.py` — full ticket intake lifecycle
- `gateway/app/models/` — all 9 SQLAlchemy models
- `gateway/app/schemas/` — Pydantic v2 schemas
- `gateway/app/config.py` — settings and config loading
- `gateway/tests/conftest.py` — async test fixtures

This phase adds Claude API integration for AI-powered classification, resolution summarization, KB article drafting, and ServiceNow two-way sync.

## What to Build

### 1. AI Classifier Service (`gateway/app/services/ai_classifier.py`)

A new service that uses the Claude API (Anthropic Python SDK) for ticket classification.

```python
import anthropic

async def ai_classify_ticket(
    *,
    title: str,
    description: str,
    requested_service: str,
    requester_department: str,
    model_name: str = "claude-sonnet-4-20250514",
    prompt_version: str = "v1",
) -> AIClassificationResult:
```

Returns:
- `category` (string)
- `subcategory` (string or null)
- `priority` (P1-P4)
- `confidence` (float 0.0-1.0)
- `reasoning` (string — short explanation)
- `model_name` (string)
- `prompt_version` (string)

Implementation:
- Use `anthropic.AsyncAnthropic()` client.
- System prompt: You are an IT service desk classifier. Given a ticket title and description, classify it into exactly one category and assign a priority.
- Provide the list of valid categories: access_request, onboarding, payroll_inquiry, sap_issue, purchase_order, budget_validation, server_issue, disk_space, service_restart, general_inquiry.
- Ask for JSON output with fields: category, subcategory, priority, confidence, reasoning.
- Parse the JSON response. If parsing fails, return a result with confidence=0.0 so fallback kicks in.
- Use `ANTHROPIC_API_KEY` from settings.

### 2. AI Decision Logger (`gateway/app/services/ai_logger.py`)

Records every AI call to the `ai_decision` table for audit/debugging.

```python
async def log_ai_decision(
    session: AsyncSession,
    ticket_id: UUID,
    decision_type: str,  # "classification", "routing_assist", "summary", "kb_draft"
    model_name: str,
    prompt_version: str,
    input_text: str,
    output_json: dict,
    confidence: float,
    accepted: bool,
) -> AIDecision:
```

- Hash the input text (SHA-256) and store as `input_hash`.
- Redact the input: truncate to 500 chars, replace email addresses with [EMAIL], replace names with [NAME] if they look like the requester. Store as `redacted_input`.
- Store the full output JSON in `output_json`.

### 3. Confidence Threshold and Fallback Logic

Update the ticket intake route (`gateway/app/routes/tickets.py`) to:

1. First, try AI classification (if `ANTHROPIC_API_KEY` is set and not empty).
2. If AI confidence >= threshold (0.7 by default, configurable via `AI_CONFIDENCE_THRESHOLD` env var):
   - Use AI result for category, priority
   - Set `classification_source` = "ai"
3. If AI confidence < threshold OR AI call fails OR API key not set:
   - Fall back to rule-based classifier (existing `classify_ticket`)
   - Set `classification_source` = "rule"
4. Log the AI decision regardless of whether it was accepted.
5. Record appropriate audit events.

Add to settings:
- `AI_CONFIDENCE_THRESHOLD` (float, default 0.7)
- `AI_MODEL_NAME` (string, default "claude-sonnet-4-20250514")

### 4. Resolution Summary Service (`gateway/app/services/ai_summarizer.py`)

Generate a resolution summary when a ticket is resolved.

```python
async def generate_resolution_summary(
    *,
    title: str,
    description: str,
    events: list[dict],  # list of audit events
    model_name: str = "claude-sonnet-4-20250514",
) -> str:
```

- System prompt: Summarize this IT ticket resolution in 2-3 sentences for handoff notes.
- Include the ticket title, description, and key events in the prompt.
- Return the summary text.
- Log the AI decision.

### 5. KB Article Draft Service (`gateway/app/services/ai_kb_drafter.py`)

Generate a knowledge base article draft from a resolved ticket.

```python
async def draft_kb_article(
    *,
    title: str,
    description: str,
    resolution_summary: str,
    category: str,
    model_name: str = "claude-sonnet-4-20250514",
) -> KBDraftResult:
```

Returns:
- `article_title` (string)
- `summary` (string — 1-2 sentence summary)
- `body` (string — full KB article in markdown)
- `category` (string)

Implementation:
- System prompt: Write a knowledge base article for IT support. Include: Problem Description, Root Cause (if determinable), Solution Steps, and Prevention Tips.
- Store draft in `knowledge_article` table with `draft_status` = "draft".
- Log the AI decision.

### 6. Ticket Resolution Endpoint

Add a new route to handle ticket resolution:

`POST /api/v1/tickets/{ticket_id}/resolve`

Request body:
```json
{
    "resolution_code": "fixed",
    "resolution_notes": "Optional notes from the agent"
}
```

Logic:
1. Validate ticket exists and is in a resolvable status (in_progress, waiting_on_external, manual_review).
2. Update ticket status to `resolved`, set `resolved_at`, `resolution_code`.
3. Generate AI resolution summary (async, don't block response).
4. Generate AI KB article draft (async, don't block response).
5. Record audit events for status change.
6. Return updated ticket.

### 7. ServiceNow Integration (`gateway/app/services/servicenow.py`)

Two-way sync with ServiceNow Developer Instance.

#### ServiceNow Client

```python
class ServiceNowClient:
    def __init__(self, instance_url: str, username: str, password: str):
        ...

    async def create_incident(self, ticket: dict) -> dict:
        """Create an incident in ServiceNow, return the sys_id and number."""

    async def update_incident(self, sys_id: str, updates: dict) -> dict:
        """Update an existing incident."""

    async def get_incident(self, sys_id: str) -> dict:
        """Get incident details by sys_id."""

    async def get_incidents_since(self, since: datetime) -> list[dict]:
        """Get incidents updated since a timestamp for inbound sync."""
```

Use httpx for HTTP calls. ServiceNow REST API:
- Base URL: `{instance_url}/api/now/table/incident`
- Auth: Basic auth (username/password)
- Content-Type: application/json
- Accept: application/json

#### Outbound Sync (Local -> ServiceNow)

When a ticket is created locally, optionally push to ServiceNow:
- Create an `external_ticket_link` record with `system_name="servicenow"`, `direction="outbound"`, `sync_state="pending"`.
- Background task pushes to ServiceNow API.
- On success: update `sync_state="synced"`, store `external_id` (ServiceNow sys_id).
- On failure: update `sync_state="failed"`.

#### Inbound Sync (ServiceNow -> Local)

Add a webhook endpoint for ServiceNow to call:

`POST /api/v1/servicenow/webhook`

- Accepts ServiceNow incident payload.
- Creates a local ticket using the standard intake contract.
- Sets `source_system="servicenow"`, `source_record_id` = ServiceNow sys_id.
- Idempotency: uses ServiceNow sys_id as `idempotency_key`.
- Creates `external_ticket_link` with `direction="inbound"`, `sync_state="synced"`.

#### Polling Sync (alternative to webhook)

Add a service for polling ServiceNow for changes:

```python
async def poll_servicenow_incidents(since: datetime) -> list[dict]:
```

- Query ServiceNow for incidents updated since last sync.
- For each incident:
  - If exists in `external_ticket_link` -> update local ticket status if changed.
  - If new -> create via standard intake.
- Track `last_sync_at` per external link.

### 8. ServiceNow Settings

Add to settings / `.env.example`:
```
SERVICENOW_INSTANCE_URL=https://devXXXXX.service-now.com
SERVICENOW_USERNAME=admin
SERVICENOW_PASSWORD=changeme
SERVICENOW_SYNC_ENABLED=false
```

These should be optional. If not set, ServiceNow features are disabled gracefully.

### 9. ServiceNow Routes (`gateway/app/routes/servicenow.py`)

- `POST /api/v1/servicenow/webhook` — Inbound webhook from ServiceNow
- `POST /api/v1/servicenow/sync` — Trigger a manual poll sync (for demo purposes)
- `GET /api/v1/servicenow/links` — List all external ticket links

Register in `gateway/app/main.py`.

### 10. Tests

**`gateway/tests/test_ai_classifier.py`**:
- Mock the Anthropic client.
- Test successful classification with high confidence -> AI result used.
- Test low confidence -> fallback to rules.
- Test API failure -> fallback to rules.
- Test AI decision is logged in `ai_decision` table.

**`gateway/tests/test_ai_summarizer.py`**:
- Mock the Anthropic client.
- Test summary generation returns string.
- Test AI decision logged.

**`gateway/tests/test_ai_kb_drafter.py`**:
- Mock the Anthropic client.
- Test KB draft creation.
- Test article stored in `knowledge_article` table.

**`gateway/tests/test_servicenow.py`**:
- Mock httpx calls to ServiceNow.
- Test outbound sync: ticket created -> ServiceNow incident created -> external link stored.
- Test inbound webhook: ServiceNow payload -> local ticket created with correct source_system.
- Test idempotency: same ServiceNow incident ID doesn't create duplicate.
- Test sync state tracking (pending -> synced, pending -> failed).

**Update `gateway/tests/test_tickets.py`**:
- Add test for ticket creation with AI classification (mocked).
- Add test for confidence fallback.
- Add test for resolve endpoint.

## Dependencies

Add to `gateway/requirements.txt`:
```
anthropic>=0.40.0
```

## Constraints

- All Claude API calls must be mocked in tests. Never make real API calls in tests.
- ServiceNow calls must also be mocked. Never make real HTTP calls in tests.
- If `ANTHROPIC_API_KEY` is not set, AI features degrade gracefully (rule-based fallback).
- If `SERVICENOW_INSTANCE_URL` is not set, ServiceNow features are disabled.
- Redact sensitive data before storing AI inputs.
- Do NOT start uvicorn or any server process.
- Do NOT run `pip install`.
- Do NOT modify module files outside `gateway/`.
- Async throughout. Pydantic v2 style.

## Acceptance Criteria

- AI classifier works with mocked Claude API responses
- Confidence threshold triggers fallback to rule-based classifier
- AI decisions logged in `ai_decision` table with hashed/redacted inputs
- Resolution summary generated on ticket resolve
- KB article drafted on ticket resolve
- ServiceNow client can create/update/get incidents (mocked)
- Inbound webhook creates local ticket with correct source_system
- Outbound sync creates external_ticket_link
- Idempotency prevents duplicate ServiceNow imports
- All new and existing tests pass
