from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


VALID_CATEGORIES: tuple[str, ...] = (
    "access_request",
    "onboarding",
    "payroll_inquiry",
    "sap_issue",
    "purchase_order",
    "budget_validation",
    "server_issue",
    "disk_space",
    "service_restart",
    "general_inquiry",
)

VALID_PRIORITIES: tuple[str, ...] = ("P1", "P2", "P3", "P4")


class AIClassificationResult(BaseModel):
    category: str | None = None
    subcategory: str | None = None
    priority: str = "P3"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reasoning: str = ""
    model_name: str
    prompt_version: str

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str | None) -> str | None:
        if value is None or value in VALID_CATEGORIES:
            return value
        raise ValueError("Invalid category.")

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, value: str) -> str:
        if value not in VALID_PRIORITIES:
            raise ValueError("Invalid priority.")
        return value


class KBDraftResult(BaseModel):
    article_title: str
    summary: str
    body: str
    category: str
