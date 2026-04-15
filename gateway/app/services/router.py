from __future__ import annotations

from dataclasses import dataclass

from app.config import RoutingRule, RoutingRulesConfig


@dataclass(frozen=True, slots=True)
class RoutingAssignment:
    assigned_team: str
    assigned_module: str
    routing_policy_version: str


def route_ticket(
    *,
    category: str | None,
    requester_department: str,
    routing_rules: RoutingRulesConfig,
) -> RoutingAssignment:
    rule = _find_rule(
        category=category,
        requester_department=requester_department,
        rules=routing_rules.rules,
    )

    if rule is None:
        return RoutingAssignment(
            assigned_team=routing_rules.default.route_to_team,
            assigned_module=routing_rules.default.route_to_module,
            routing_policy_version=routing_rules.version,
        )

    return RoutingAssignment(
        assigned_team=rule.route_to_team,
        assigned_module=rule.route_to_module,
        routing_policy_version=routing_rules.version,
    )


def _find_rule(
    *,
    category: str | None,
    requester_department: str,
    rules: list[RoutingRule],
) -> RoutingRule | None:
    if category is None:
        return None

    normalized_department = requester_department.casefold()
    category_rules = [rule for rule in rules if rule.category == category]

    for rule in category_rules:
        if rule.department and rule.department.casefold() == normalized_department:
            return rule

    for rule in category_rules:
        if rule.department is None:
            return rule

    return None
