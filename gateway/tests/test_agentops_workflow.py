from __future__ import annotations

from app.agentops.workflow import ITSupportWorkflow


def test_low_risk_password_reset_completes_without_approval(settings):
    state = ITSupportWorkflow(settings).invoke(
        employee_id="E-100",
        query="My password is locked and I cannot login",
        affected_system="identity",
        severity="P3",
    )
    assert state["category"] == "access"
    assert state["proposed_action"] == "reset_password"
    assert state["approval_required"] is False
    assert state["status"] == "completed"
    assert state["result"]["secret_material_logged"] is False
    assert state["result"]["policy_citations"][0]["policy_id"] == "POL-ACC-001"
    assert [span["node_name"] for span in state["spans"]] == [
        "classify",
        "retrieve_policy",
        "diagnose",
        "propose_action",
        "risk_gate",
        "execute",
        "finalize",
    ]


def test_production_restart_stops_at_human_gate(settings):
    state = ITSupportWorkflow(settings).invoke(
        employee_id="E-200",
        query="Payroll production service is unavailable; restart it",
        affected_system="payroll-prod",
        severity="P1",
    )
    assert state["category"] == "operations"
    assert state["risk_level"] == "high"
    assert state["approval_required"] is True
    assert state["status"] == "awaiting_approval"
    assert state["result"]["proposed_action"] == "restart_service"
    assert state["spans"][-1]["node_name"] == "await_approval"


def test_named_approval_allows_governed_restart(settings):
    state = ITSupportWorkflow(settings).invoke(
        employee_id="E-200",
        query="Payroll production service is unavailable; restart it",
        affected_system="payroll-prod",
        severity="P1",
        approval_granted=True,
        approved_by="incident.commander@example.com",
    )
    assert state["status"] == "completed"
    assert state["result"]["approved_by"] == "incident.commander@example.com"
    assert state["result"]["pre_health"]["status"] == "degraded"
    assert state["result"]["post_health"]["status"] == "healthy"


def test_security_case_never_auto_contains(settings):
    state = ITSupportWorkflow(settings).invoke(
        employee_id="E-300",
        query="I clicked a phishing link and my laptop may be compromised",
        affected_system="employee-laptop",
        severity="P2",
    )
    assert state["category"] == "security"
    assert state["proposed_action"] == "isolate_device"
    assert state["status"] == "awaiting_approval"
    assert "POL-SEC-004" in {item["policy_id"] for item in state["policy_hits"]}


def test_foundry_mode_degrades_safely_when_endpoint_is_missing(settings):
    changed = settings.model_copy(update={"agentops_backend": "foundry", "foundry_project_endpoint": None})
    state = ITSupportWorkflow(changed).invoke(
        employee_id="E-400",
        query="My VPN will not connect",
        affected_system="corporate-vpn",
        severity="P3",
    )
    assert state["status"] == "completed"
    assert state["model_backend"] == "deterministic-fallback"
    assert "Foundry fallback reason" in state["diagnosis"]
