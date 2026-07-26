# Enterprise Integration Hub

Enterprise Integration Hub is a multi-service workflow hub for enterprise ticket intake, routing, workflow dispatch, SLA tracking, external-system sync, and operator visibility. The codebase is already beyond planning stage; the main improvement here is surfacing one concrete end-to-end path so a reviewer can see the system move a ticket through the gateway lifecycle.

## Azure AgentOps

The hub now includes a durable IT-support agent workflow built with LangGraph and an optional Microsoft Foundry model backend. Policy retrieval, structured diagnosis, guarded tools, named human approval, MCP exposure, OpenTelemetry spans, a 25-case evaluation dataset, Docker CI, Bicep, and a GitHub OIDC deployment workflow are included.

- [Architecture and deployment guide](docs/AGENTOPS.md)
- [Evaluation report](artifacts/agentops_eval_report.json)
- `POST /api/v1/agentops/runs`
- `POST /api/v1/agentops/runs/{run_id}/decision`
- `GET /api/v1/agentops/runs/{run_id}`
- `GET /api/v1/agentops/metrics/summary`

The Foundry integration uses the current project endpoint form (`https://<account>.services.ai.azure.com/api/projects/<project>`) and `DefaultAzureCredential`. Deterministic execution remains available for local verification and becomes an explicit fallback if the configured cloud model cannot be reached.

## Real End-To-End Path

The current exported lifecycle artifact lives in [artifacts/ops_outage_e2e.json](/C:/Users/LENOVO/Specializations/Workflow%20Automation/EnterpriseIntegrationHub/artifacts/ops_outage_e2e.json).

Scenario:

- synthetic production API outage
- intake through `POST /api/v1/tickets`
- rule-based classification to `server_issue`
- routing to module `ops` and team `ops_it`
- workflow dispatch recorded
- workflow callback marked `completed`
- ticket moved to `resolved`

Captured event sequence:

1. `ticket.created`
2. `ticket.classified`
3. `ticket.routed`
4. `ticket.status_changed`
5. `ticket.status_changed`
6. `ticket.sla_set`
7. `ticket.workflow_dispatched`
8. `ticket.workflow_completed`
9. `ticket.resolution_notes_added`
10. `ticket.status_changed`

## Artifact Highlights

Representative outputs from the exported path:

```json
{
  "category": "server_issue",
  "assigned_team": "ops_it",
  "assigned_module": "ops",
  "status": "routed"
}
```

```json
{
  "workflow_run": {
    "workflow_name": "ticket_processing",
    "status": "completed",
    "duration_ms": 22
  }
}
```

```json
{
  "resolution_code": "fixed",
  "status": "resolved"
}
```

One subtle but useful detail from the real path: the intake payload sends `priority_hint: P1`, but the rule-based classifier normalizes the stored ticket priority to `P3` under the current classification rules. That is the sort of implementation detail that was hard to see before the artifact existed.

## Repo Layout

- `gateway/`
  - FastAPI gateway, SQLAlchemy models, route handlers, workflow dispatch, AI helpers, and tests
- `modules/`
  - domain-specific services for `finance`, `general`, `hr`, and `ops`
- `dashboard/`
  - Streamlit dashboard
- `config/`
  - routing and SLA policies
- `n8n/`
  - workflow JSON
- `scripts/`
  - demo and export helpers

## Regenerate The End-To-End Artifact

From the project root:

```powershell
python scripts/export_e2e_path.py
```

That script uses the gateway app directly with a sqlite-backed export database and writes:

- [artifacts/ops_outage_e2e.json](/C:/Users/LENOVO/Specializations/Workflow%20Automation/EnterpriseIntegrationHub/artifacts/ops_outage_e2e.json)

## Existing Demo

There is also a shell demo at [scripts/demo.sh](/C:/Users/LENOVO/Specializations/Workflow%20Automation/EnterpriseIntegrationHub/scripts/demo.sh) for a live stack. The new JSON export is useful because it gives the repo a durable proof artifact even when the full docker stack is not running.

## Current Gaps

- The exported path currently exercises the gateway lifecycle rather than every downstream module.
- The `list_tickets` call in the exported artifact returns an empty list after resolution because the query filters on `assigned_team=ops_it` and `priority=P1`, while the actual stored priority is `P3`.
- The next pass should add one module-specific end-to-end artifact, not just the gateway path.
- The Azure deployment workflow is credential-gated: it requires GitHub OIDC secrets, an approved database URL, and an existing Microsoft Foundry project/model deployment.

## Current platform references

- [Microsoft Foundry project/agent endpoint contract](https://learn.microsoft.com/en-us/rest/api/microsoft-foundry/aiproject)
- [Microsoft Foundry hosted agents with LangGraph support](https://learn.microsoft.com/en-us/azure/foundry/agents/quickstarts/quickstart-deploy-own-code)
- [LangGraph StateGraph](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [Azure Monitor OpenTelemetry for Python](https://learn.microsoft.com/en-us/azure/azure-monitor/app/opentelemetry-configuration)
