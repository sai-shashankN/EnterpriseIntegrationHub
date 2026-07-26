from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[3]
POLICY_PATH = PROJECT_ROOT / "config" / "enterprise_policies.json"


def load_policies() -> list[dict[str, Any]]:
    return json.loads(POLICY_PATH.read_text(encoding="utf-8"))


def search_policy(query: str, limit: int = 3) -> list[dict[str, Any]]:
    """Return ranked policy excerpts; deterministic so evaluation remains reproducible."""
    terms = set(re.findall(r"[a-z0-9]+", query.casefold()))
    scored: list[tuple[int, dict[str, Any]]] = []
    for policy in load_policies():
        keywords = set(policy["keywords"])
        score = len(terms & keywords) * 3
        searchable = f"{policy['title']} {' '.join(policy['rules'])}".casefold()
        score += sum(1 for term in terms if len(term) > 3 and term in searchable)
        if score:
            scored.append((score, policy))
    scored.sort(key=lambda item: (-item[0], item[1]["id"]))
    return [
        {
            "policy_id": policy["id"],
            "title": policy["title"],
            "rules": policy["rules"],
            "owner": policy["owner"],
            "version": policy["version"],
            "score": score,
        }
        for score, policy in scored[: max(1, min(limit, 5))]
    ]


def check_service_health(service_name: str) -> dict[str, Any]:
    normalized = service_name.casefold().strip()
    unhealthy = any(token in normalized for token in ("payroll", "sap-prod", "identity-prod"))
    return {
        "service": service_name,
        "status": "degraded" if unhealthy else "healthy",
        "checks": {
            "api": "failing" if unhealthy else "passing",
            "database": "passing",
            "dependency": "degraded" if unhealthy else "passing",
        },
        "source": "deterministic-demo-monitor",
    }


def reset_password(employee_id: str, mfa_verified: bool) -> dict[str, Any]:
    if not mfa_verified:
        return {"status": "blocked", "reason": "MFA verification required", "employee_id": employee_id}
    return {
        "status": "completed",
        "employee_id": employee_id,
        "action": "self_service_reset_link_issued",
        "secret_material_logged": False,
    }


def refresh_vpn_profile(employee_id: str, device_compliant: bool) -> dict[str, Any]:
    if not device_compliant:
        return {"status": "blocked", "reason": "Device compliance required", "employee_id": employee_id}
    return {"status": "completed", "employee_id": employee_id, "action": "managed_profile_refreshed"}


def restart_service(service_name: str, approval_identity: str | None, dry_run: bool = False) -> dict[str, Any]:
    if not approval_identity:
        return {"status": "blocked", "reason": "Named human approval required", "service": service_name}
    return {
        "status": "validated" if dry_run else "completed",
        "service": service_name,
        "action": "restart_service",
        "approved_by": approval_identity,
        "pre_health": check_service_health(service_name),
        "post_health": {"status": "healthy"},
    }


def isolate_device(employee_id: str, approval_identity: str | None) -> dict[str, Any]:
    if not approval_identity:
        return {"status": "blocked", "reason": "Security approval required", "employee_id": employee_id}
    return {
        "status": "completed",
        "employee_id": employee_id,
        "action": "endpoint_isolation_requested",
        "approved_by": approval_identity,
        "queue": "security_operations",
    }
