# Azure AgentOps extension

The AgentOps extension adds a governed IT-support workflow to the existing Enterprise Integration Hub. It is designed to demonstrate the pieces enterprise GenAI roles usually need to see together: a stateful graph, model-provider boundary, policy grounding, human approval, tools, durable audit spans, repeatable evaluation, containers, CI, and an Azure deployment path.

## Workflow

```text
classify
  → retrieve_policy
  → diagnose (Microsoft Foundry or deterministic fallback)
  → propose_action
  → risk_gate
      ├─ low risk → execute → finalize
      └─ high risk → await named human decision
                         ├─ approve → execute → finalize
                         └─ deny → stop
```

The model can write a diagnosis, but it cannot authorize a remediation. Policy-backed deterministic code owns the action and approval decision.

## API example

```powershell
$headers = @{"X-API-Key" = "changeme"}
$run = Invoke-RestMethod `
  -Method Post `
  -Uri http://localhost:8000/api/v1/agentops/runs `
  -Headers $headers `
  -ContentType application/json `
  -Body (@{
    employee_id = "E-200"
    query = "Payroll production outage, restart the service"
    affected_system = "payroll-prod"
    severity = "P1"
  } | ConvertTo-Json)

Invoke-RestMethod `
  -Method Post `
  -Uri "http://localhost:8000/api/v1/agentops/runs/$($run.id)/decision" `
  -Headers $headers `
  -ContentType application/json `
  -Body (@{
    reviewer = "incident.commander@example.com"
    decision = "approve"
    notes = "INC-4201 approved emergency restart"
  } | ConvertTo-Json)
```

## Microsoft Foundry

Set:

```text
AGENTOPS_BACKEND=foundry
FOUNDRY_PROJECT_ENDPOINT=https://<account>.services.ai.azure.com/api/projects/<project>
FOUNDRY_MODEL_DEPLOYMENT_NAME=gpt-4.1-mini
```

Authentication uses `DefaultAzureCredential`, so local development can use `az login` and Azure Container Apps can use managed identity. If the SDK, identity, endpoint, or model call fails, the workflow records `deterministic-fallback`; it never silently invents a successful model call.

## MCP tools

Run the stdio MCP server:

```powershell
Set-Location gateway
python mcp_server.py
```

Tools:

- `policy_search`: versioned policy retrieval
- `service_health`: read-only health evidence
- `approved_service_restart`: named approval required; dry-run defaults on

The LangGraph workflow and MCP server call the same tool functions, preventing separate “demo logic” from drifting away from the service logic.

## Evaluation and observability

```powershell
python scripts/run_agentops_evals.py
```

The 25-case dataset covers access, network, production operations, security, and general IT. The artifact records exact category/action/approval/status checks, trace completeness, latency, and estimated model cost.

Each graph node creates:

- an OpenTelemetry span;
- a structured JSON log with trace ID, node, duration, risk, and approval state;
- a durable `agent_span` row tied to `agent_run`.

`APPLICATIONINSIGHTS_CONNECTION_STRING` enables the Azure Monitor OpenTelemetry distribution. A generic `OTEL_EXPORTER_OTLP_ENDPOINT` is also supported.

## Azure deployment

`infra/main.bicep` provisions:

- Azure Container Registry;
- Azure Container Apps environment and externally reachable gateway;
- system-assigned managed identity with `AcrPull`;
- Log Analytics;
- workspace-based Application Insights;
- secrets for the database URL and gateway API key.

The manual `Deploy AgentOps to Azure` workflow uses GitHub OIDC, provisions Bicep, builds in ACR, updates the Container App, and health-checks the public URL. It expects an approved database URL and an existing Microsoft Foundry project endpoint.
