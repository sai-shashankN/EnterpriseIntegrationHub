from __future__ import annotations

from copy import deepcopy
from typing import Any

from fastapi import APIRouter, HTTPException


PAYROLL_EMPLOYEES: list[dict[str, Any]] = [
    {
        "employee_id": "HR-1001",
        "employee_name": "Avery Brooks",
        "employee_email": "avery.brooks@example.demo",
        "department": "Engineering",
        "role_title": "Senior Platform Engineer",
        "salary": 132000,
        "currency": "USD",
        "last_pay_date": "2026-03-31",
        "benefits_summary": {
            "medical": "PPO Gold",
            "dental": "Premium Dental",
            "vision": "Standard Vision",
            "retirement": "6% 401(k) match",
        },
        "tax_profile": {"filing_status": "Single", "state": "CA"},
        "pay_stubs": [
            {"pay_date": "2026-03-31", "gross_pay": 5500.0, "net_pay": 3810.4, "bonus": 0.0},
            {"pay_date": "2026-03-15", "gross_pay": 5500.0, "net_pay": 3808.7, "bonus": 250.0},
        ],
    },
    {
        "employee_id": "HR-1002",
        "employee_name": "Jordan Patel",
        "employee_email": "jordan.patel@example.demo",
        "department": "Finance",
        "role_title": "FP&A Analyst",
        "salary": 98000,
        "currency": "USD",
        "last_pay_date": "2026-03-31",
        "benefits_summary": {
            "medical": "HSA Preferred",
            "dental": "Standard Dental",
            "vision": "Standard Vision",
            "retirement": "5% 401(k) match",
        },
        "tax_profile": {"filing_status": "Married", "state": "TX"},
        "pay_stubs": [
            {"pay_date": "2026-03-31", "gross_pay": 4083.33, "net_pay": 2944.52, "bonus": 0.0},
            {"pay_date": "2026-03-15", "gross_pay": 4083.33, "net_pay": 2932.14, "bonus": 0.0},
        ],
    },
    {
        "employee_id": "HR-1003",
        "employee_name": "Maya Chen",
        "employee_email": "maya.chen@example.demo",
        "department": "Operations",
        "role_title": "IT Operations Manager",
        "salary": 117500,
        "currency": "USD",
        "last_pay_date": "2026-03-31",
        "benefits_summary": {
            "medical": "PPO Silver",
            "dental": "Premium Dental",
            "vision": "Premium Vision",
            "retirement": "6% 401(k) match",
        },
        "tax_profile": {"filing_status": "Head of Household", "state": "WA"},
        "pay_stubs": [
            {"pay_date": "2026-03-31", "gross_pay": 4895.83, "net_pay": 3448.16, "bonus": 0.0},
            {"pay_date": "2026-03-15", "gross_pay": 4895.83, "net_pay": 3442.3, "bonus": 0.0},
        ],
    },
    {
        "employee_id": "HR-1004",
        "employee_name": "Elena Rossi",
        "employee_email": "elena.rossi@example.demo",
        "department": "Human Resources",
        "role_title": "People Operations Partner",
        "salary": 86500,
        "currency": "USD",
        "last_pay_date": "2026-03-31",
        "benefits_summary": {
            "medical": "PPO Gold",
            "dental": "Standard Dental",
            "vision": "Standard Vision",
            "retirement": "4% 401(k) match",
        },
        "tax_profile": {"filing_status": "Single", "state": "NY"},
        "pay_stubs": [
            {"pay_date": "2026-03-31", "gross_pay": 3604.17, "net_pay": 2578.66, "bonus": 0.0},
            {"pay_date": "2026-03-15", "gross_pay": 3604.17, "net_pay": 2570.92, "bonus": 0.0},
        ],
    },
    {
        "employee_id": "HR-1005",
        "employee_name": "Noah Ahmed",
        "employee_email": "noah.ahmed@example.demo",
        "department": "Customer Support",
        "role_title": "Support Escalation Lead",
        "salary": 74250,
        "currency": "USD",
        "last_pay_date": "2026-03-31",
        "benefits_summary": {
            "medical": "HMO Standard",
            "dental": "Basic Dental",
            "vision": "Standard Vision",
            "retirement": "3% 401(k) match",
        },
        "tax_profile": {"filing_status": "Married", "state": "IL"},
        "pay_stubs": [
            {"pay_date": "2026-03-31", "gross_pay": 3093.75, "net_pay": 2264.11, "bonus": 0.0},
            {"pay_date": "2026-03-15", "gross_pay": 3093.75, "net_pay": 2258.43, "bonus": 150.0},
        ],
    },
]

PAYROLL_DIRECTORY = {employee["employee_id"]: employee for employee in PAYROLL_EMPLOYEES}

router = APIRouter(prefix="/api/v1/payroll", tags=["payroll"])


@router.get("/employees")
async def list_employees() -> list[dict[str, Any]]:
    return [
        {
            "employee_id": employee["employee_id"],
            "employee_name": employee["employee_name"],
            "department": employee["department"],
            "role_title": employee["role_title"],
            "last_pay_date": employee["last_pay_date"],
        }
        for employee in PAYROLL_EMPLOYEES
    ]


@router.get("/employees/{employee_id}")
async def get_employee(employee_id: str) -> dict[str, Any]:
    employee = PAYROLL_DIRECTORY.get(employee_id)
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    return deepcopy(employee)


@router.get("/employees/{employee_id}/pay-stubs")
async def get_pay_stubs(employee_id: str) -> list[dict[str, Any]]:
    employee = PAYROLL_DIRECTORY.get(employee_id)
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    return deepcopy(employee["pay_stubs"])
