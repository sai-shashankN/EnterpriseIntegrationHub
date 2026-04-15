from __future__ import annotations

import pytest

from app.services.router import route_ticket


@pytest.mark.parametrize(
    ("category", "department", "expected_team", "expected_module"),
    [
        ("access_request", "HR", "hr_it", "hr"),
        ("onboarding", "HR", "hr_it", "hr"),
        ("payroll_inquiry", "Finance", "hr_it", "hr"),
        ("sap_issue", "Finance", "finance_it", "finance"),
        ("purchase_order", "Finance", "finance_it", "finance"),
        ("budget_validation", "Finance", "finance_it", "finance"),
        ("server_issue", "IT", "ops_it", "ops"),
        ("disk_space", "IT", "ops_it", "ops"),
        ("service_restart", "IT", "ops_it", "ops"),
    ],
)
def test_route_ticket_uses_configured_team_and_module(
    runtime_config,
    category: str,
    department: str,
    expected_team: str,
    expected_module: str,
) -> None:
    assignment = route_ticket(
        category=category,
        requester_department=department,
        routing_rules=runtime_config.routing_rules,
    )

    assert assignment.assigned_team == expected_team
    assert assignment.assigned_module == expected_module
    assert assignment.routing_policy_version == runtime_config.routing_rules.version


def test_route_ticket_uses_default_for_unknown_category(runtime_config) -> None:
    assignment = route_ticket(
        category="unknown_category",
        requester_department="IT",
        routing_rules=runtime_config.routing_rules,
    )

    assert assignment.assigned_team == "general_support"
    assert assignment.assigned_module == "general"
