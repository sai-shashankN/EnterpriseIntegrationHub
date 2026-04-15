from __future__ import annotations

import pytest

from app.services.classifier import classify_ticket


@pytest.mark.parametrize(
    ("title", "description", "expected_category"),
    [
        ("Access needed", "Need login credentials for the portal", "access_request"),
        ("New employee setup", "This is a new hire onboarding task", "onboarding"),
        ("Payroll issue", "My salary and benefits look wrong", "payroll_inquiry"),
        ("SAP broken", "SAP ERP transaction code fails", "sap_issue"),
        ("PO blocked", "Purchase order requisition is pending", "purchase_order"),
        ("Budget question", "Need funding against a cost center", "budget_validation"),
        ("Prod outage", "Server is down with 503 responses", "server_issue"),
        ("Storage alert", "Disk full and low space warning", "disk_space"),
        ("Restart service", "The app is frozen and not responding", "service_restart"),
    ],
)
def test_classify_ticket_matches_expected_category(
    title: str,
    description: str,
    expected_category: str,
) -> None:
    result = classify_ticket(
        title=title,
        description=description,
        requested_service="general",
        requester_department="IT",
    )

    assert result.category == expected_category
    assert result.classification_source == "rule"


@pytest.mark.parametrize(
    ("text", "expected_priority"),
    [
        ("urgent production down incident", "P1"),
        ("Please review this request", "P3"),
        ("minor issue with low priority", "P4"),
    ],
)
def test_classify_ticket_assigns_priority(text: str, expected_priority: str) -> None:
    result = classify_ticket(
        title=text,
        description="",
        requested_service="general",
        requester_department="IT",
    )

    assert result.priority == expected_priority


def test_classify_ticket_returns_none_for_unknown_input() -> None:
    result = classify_ticket(
        title="Question about cafeteria hours",
        description="Need information only, no system changes.",
        requested_service="general",
        requester_department="Facilities",
    )

    assert result.category is None
    assert result.subcategory is None
    assert result.priority == "P3"
