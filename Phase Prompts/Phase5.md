# Phase 5: Reporting, Notifications, and Hardening

You are building the final phase of the Enterprise Integration Hub. Phases 1-4 are complete: project skeleton, core ticket lifecycle, AI + ServiceNow integration, and all four domain modules (HR/Python, Finance/Java, Ops/PowerShell, General/Python).

Read PLAN.md for the full analytics/instrumentation requirements. Read existing code to understand what's built.

This phase adds: SLA breach detection and escalation, notifications, manual review checkpoints, reporting views, Streamlit dashboard, failure injection tests, seed data, and a demo script.

## What to Build

### 1. SLA Breach Detection Service (`gateway/app/services/sla_monitor.py`)

A service that checks for SLA breaches and triggers escalation.

```python
async def check_sla_breaches() -> list[dict]:
    """
    Query all open tickets where:
    - response_due_at < now AND first_response_at IS NULL (response breach)
    - resolution_due_at < now AND resolved_at IS NULL (resolution breach)
    Record breaches in sla_deadline table and return list of breached tickets.
    """
```

For each breached ticket:
1. Update `sla_deadline.response_breached_at` or `resolution_breached_at` with current timestamp.
2. Increment `sla_deadline.escalation_level`.
3. Update `sla_deadline.last_evaluated_at`.
4. If ticket status is not already `manual_review` or `escalated`, update to appropriate status.
5. Record `ticket.escalated` audit event.
6. Trigger notification (see below).

### 2. Notification Service (`gateway/app/services/notifications.py`)

Send notifications when events occur.

```python
async def send_notification(
    channel: str,  # "slack", "email", "log"
    recipient: str,
    subject: str,
    message: str,
    correlation_id: str,
    metadata: dict | None = None,
) -> bool:
```

Channels:
- **Slack** (mock): POST to a configurable webhook URL. If `SLACK_WEBHOOK_URL` is not set, log instead.
- **Email** (mock): Log the email content with recipient, subject, body. Do NOT actually send email.
- **Log** (default fallback): Write notification to structured log.

Notification triggers:
- Ticket created -> notify assigned team
- Ticket escalated -> notify escalation target from SLA config
- Ticket resolved -> notify requester
- SLA breach -> notify team lead + escalation target

Add to settings:
- `SLACK_WEBHOOK_URL` (optional)
- `NOTIFICATION_CHANNEL` (default: "log")

### 3. Manual Review Endpoints (`gateway/app/routes/operator.py`)

Operator endpoints for manual actions:

`POST /api/v1/operator/tickets/{ticket_id}/approve`
- Moves ticket from `manual_review` to `in_progress` or `resolved`.
- Body: `{"decision": "approve|reject", "notes": "optional"}`
- Records audit event.
- Requires API key auth.

`POST /api/v1/operator/tickets/{ticket_id}/reassign`
- Reassign ticket to a different team/module.
- Body: `{"assigned_team": "string", "assigned_module": "string", "reason": "string"}`
- Records audit event.
- Requires API key auth.

`GET /api/v1/operator/escalations`
- List all currently escalated tickets (SLA breached, pending manual review).
- Returns tickets with SLA breach details.

Register router in `gateway/app/main.py`.

### 4. PostgreSQL Reporting Views

Create a new Alembic migration that adds reporting views:

`CREATE VIEW v_ticket_summary AS`
- ticket_id, title, category, priority, status, assigned_team, assigned_module
- created_at, resolved_at, closed_at
- response_due_at, resolution_due_at
- response_breached (boolean), resolution_breached (boolean)
- time_to_first_response_minutes, time_to_resolution_minutes
- classification_source, ai_confidence (from ai_decision if exists)
- event_count

`CREATE VIEW v_sla_metrics AS`
- priority, total_tickets, response_breached_count, resolution_breached_count
- avg_response_minutes, avg_resolution_minutes
- response_attainment_pct, resolution_attainment_pct

`CREATE VIEW v_team_performance AS`
- assigned_team, total_tickets, open_tickets, resolved_tickets, escalated_tickets
- avg_resolution_minutes, sla_attainment_pct

`CREATE VIEW v_intake_volume AS`
- date (day), source_system, category, priority, ticket_count

`CREATE VIEW v_module_health AS`
- module, total_executions, completed, failed, avg_duration_ms, failure_rate_pct
- (from module_execution table)

`CREATE VIEW v_classification_quality AS`
- classification_source, total, manual_override_count, manual_override_rate
- avg_ai_confidence (where source = 'ai')

### 5. Streamlit Dashboard (`dashboard/app.py`)

Replace the placeholder with a real dashboard. Use `psycopg2` to query the reporting views.

Pages/sections:

**Overview Page:**
- Total open tickets (big number)
- Tickets by status (bar chart)
- Tickets by priority (pie chart)
- Intake volume over time (line chart, from v_intake_volume)

**SLA Performance Page:**
- SLA attainment by priority (table from v_sla_metrics)
- Response attainment % (gauge or big number)
- Resolution attainment % (gauge or big number)
- Breached tickets list (from v_ticket_summary where breached)

**Team Performance Page:**
- Performance by team (table from v_team_performance)
- Open vs resolved by team (bar chart)
- Average resolution time by team (bar chart)

**Module Health Page:**
- Module execution stats (table from v_module_health)
- Failure rate by module (bar chart)
- Average duration by module (bar chart)

**Classification Quality Page:**
- Classification source distribution (pie chart from v_classification_quality)
- Manual override rate (big number)
- AI confidence distribution (histogram, query ai_decision table directly)

**Ticket Explorer Page:**
- Searchable/filterable table of tickets
- Click to view ticket details and event history
- Filters: status, priority, team, category, date range

Dashboard config:
- `DASHBOARD_DB_URL` env var (PostgreSQL connection string, non-async)
- Page title: "Enterprise Integration Hub"
- Sidebar navigation between pages
- Auto-refresh option (30s, 60s, off)

Update `dashboard/requirements.txt`:
```
streamlit>=1.30.0
psycopg2-binary>=2.9.9
pandas>=2.1.0
plotly>=5.18.0
```

### 6. Seed Data Script (`scripts/seed_data.py`)

Replace the placeholder with a real seed script that:

1. Creates 30-50 demo tickets spanning all categories and priorities.
2. Tickets should have realistic titles and descriptions (mix of HR, Finance, Ops, General).
3. Distribute across statuses: some new, some in_progress, some resolved, some escalated.
4. Create audit events for each ticket.
5. Create some SLA breaches (tickets past due).
6. Create a few AI decisions (mocked).
7. Create a few KB articles.
8. Create a few module executions.
9. Create some ServiceNow external links.

Use httpx to call the gateway API or use SQLAlchemy directly.

The script should be runnable with: `python scripts/seed_data.py`
It should be idempotent (check if data already exists).

### 7. Demo Script (`scripts/demo.sh`)

A bash script that demonstrates the full system:

```bash
#!/bin/bash
# Enterprise Integration Hub - End-to-End Demo

echo "=== Enterprise Integration Hub Demo ==="

# 1. Check gateway health
echo "1. Checking gateway health..."
curl -s http://localhost:8000/health | python -m json.tool

# 2. Create a ticket
echo "2. Creating a ticket..."
TICKET=$(curl -s -X POST http://localhost:8000/api/v1/tickets \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{...}')
echo $TICKET | python -m json.tool
TICKET_ID=$(echo $TICKET | python -c "import sys,json; print(json.load(sys.stdin)['id'])")

# 3. View ticket events
echo "3. Viewing ticket events..."
curl -s http://localhost:8000/api/v1/tickets/$TICKET_ID/events \
  -H "X-API-Key: $API_KEY" | python -m json.tool

# 4. List tickets by team
echo "4. Listing tickets by team..."
curl -s "http://localhost:8000/api/v1/tickets?assigned_team=ops_it" \
  -H "X-API-Key: $API_KEY" | python -m json.tool

# 5. Check module health
echo "5. Checking module health..."
curl -s http://localhost:8001/health | python -m json.tool  # HR
curl -s http://localhost:8002/health | python -m json.tool  # Finance
curl -s http://localhost:8003/health | python -m json.tool  # Ops
curl -s http://localhost:8004/health | python -m json.tool  # General

# 6. Check escalations
echo "6. Checking escalations..."
curl -s http://localhost:8000/api/v1/operator/escalations \
  -H "X-API-Key: $API_KEY" | python -m json.tool

echo "=== Demo Complete ==="
```

### 8. n8n Workflow Updates

Update `n8n/workflows/ticket_processing.json` to be more realistic:
- Webhook trigger receives ticket data
- Switch node routes by `assigned_module`
- HTTP request nodes call the correct module API endpoints (ports 8001-8004)
- On module completion, call gateway callback endpoint
- On module failure, record failure event
- Timer node for SLA check (placeholder)

### 9. Failure Injection Tests (`gateway/tests/test_failure_scenarios.py`)

Test what happens when things go wrong:
- Module is unreachable (mock httpx to raise ConnectionError)
- Database is unreachable (mock session to raise OperationalError)
- n8n dispatch fails (already tested, ensure graceful handling)
- AI classification fails (already tested in Phase 3)
- ServiceNow sync fails (already tested in Phase 3)
- Invalid ticket status transition (e.g., try to resolve a "new" ticket)
- SLA breach detection with no breaches (empty result)
- SLA breach detection with mixed breaches

### 10. Gateway Tests

**`gateway/tests/test_sla_monitor.py`**:
- Test breach detection finds overdue tickets
- Test escalation level increments
- Test no false positives on non-breached tickets

**`gateway/tests/test_notifications.py`**:
- Test log notification records correctly
- Test Slack notification (mock webhook)
- Test notification on escalation

**`gateway/tests/test_operator.py`**:
- Test approve moves ticket from manual_review
- Test reject records event
- Test reassign updates team and module
- Test escalations listing

## Constraints

- Streamlit dashboard is read-only. It never writes to the database.
- Notifications default to "log" channel. No real Slack/email in tests.
- Seed data must be clearly synthetic/fake. No real employee data.
- Demo script uses curl and basic shell commands only.
- Do NOT start uvicorn, Streamlit, or any server process.
- Do NOT run pip install or alembic upgrade.
- Async SQLAlchemy in gateway. psycopg2 (sync) in dashboard.
- All new routes must require API key auth except health endpoints.

## Acceptance Criteria

- SLA breach detection correctly identifies overdue tickets
- Escalation increments level and triggers notification
- Notifications log correctly (Slack mock works when URL configured)
- Operator can approve/reject/reassign tickets
- Escalations endpoint lists all breached/manual_review tickets
- All 6 reporting views are created in Alembic migration
- Streamlit dashboard has 6 pages with real charts from reporting views
- Seed data creates 30+ realistic demo tickets across all categories
- Demo script runs end-to-end
- n8n workflow routes to correct module endpoints
- Failure injection tests cover module/DB/n8n failures
- All gateway tests pass (existing + new)
