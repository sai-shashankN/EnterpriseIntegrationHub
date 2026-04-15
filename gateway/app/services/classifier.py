from __future__ import annotations

import re
from dataclasses import dataclass

from app.models.ticket import ClassificationSource


KEYWORDS_BY_CATEGORY: dict[str, tuple[str, ...]] = {
    "access_request": ("access", "permission", "credentials", "login", "password reset"),
    "onboarding": ("onboarding", "new hire", "new employee", "first day"),
    "payroll_inquiry": ("payroll", "salary", "pay stub", "compensation", "benefits"),
    "sap_issue": ("sap", "erp", "transaction code", "t-code"),
    "purchase_order": ("purchase order", "PO", "procurement", "requisition"),
    "budget_validation": ("budget", "cost center", "funding", "approval limit"),
    "server_issue": ("server", "down", "outage", "unreachable", "503", "500"),
    "disk_space": ("disk", "storage", "capacity", "disk full", "low space"),
    "service_restart": ("restart", "hung", "frozen", "not responding", "service failed"),
}

PRIORITY_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("P1", "urgent"),
    ("P1", "critical"),
    ("P1", "production down"),
    ("P1", "P1"),
    ("P2", "high priority"),
    ("P2", "important"),
    ("P2", "P2"),
    ("P4", "low priority"),
    ("P4", "minor"),
    ("P4", "P4"),
)


@dataclass(frozen=True, slots=True)
class ClassificationResult:
    category: str | None
    subcategory: str | None
    priority: str
    classification_source: str


def classify_ticket(
    *,
    title: str,
    description: str,
    requested_service: str,
    requester_department: str,
) -> ClassificationResult:
    del requested_service
    del requester_department

    searchable_text = f"{title} {description}"
    category = _classify_category(searchable_text)
    priority = _classify_priority(searchable_text)

    return ClassificationResult(
        category=category,
        subcategory=None,
        priority=priority,
        classification_source=ClassificationSource.RULE.value,
    )


def _classify_category(searchable_text: str) -> str | None:
    for category, keywords in KEYWORDS_BY_CATEGORY.items():
        if any(_contains_keyword(searchable_text, keyword) for keyword in keywords):
            return category
    return None


def _classify_priority(searchable_text: str) -> str:
    for priority, keyword in PRIORITY_KEYWORDS:
        if _contains_keyword(searchable_text, keyword):
            return priority
    return "P3"


def _contains_keyword(searchable_text: str, keyword: str) -> bool:
    escaped_keyword = re.escape(keyword)
    pattern = rf"(?<!\w){escaped_keyword}(?!\w)"
    return re.search(pattern, searchable_text, flags=re.IGNORECASE) is not None
