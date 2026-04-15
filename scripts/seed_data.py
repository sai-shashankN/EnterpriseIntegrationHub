from __future__ import annotations

import asyncio
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import func, select


PROJECT_ROOT = Path(__file__).resolve().parents[1]
GATEWAY_ROOT = PROJECT_ROOT / "gateway"
if str(GATEWAY_ROOT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_ROOT))

from app.config import get_settings
from app.db.session import get_session_factory
from app.models.ai_decision import AIDecision, DecisionType
from app.models.event import EventVisibility, TicketEvent
from app.models.external_link import ExternalTicketLink
from app.models.knowledge import KnowledgeArticle
from app.models.module_execution import ModuleExecution, ModuleExecutionStatus
from app.models.sla import SLADeadline
from app.models.ticket import ClassificationSource, Ticket, TicketStatus
from app.models.workflow import WorkflowRun
from app.services.router import route_ticket
from app.services.sla import compute_sla_deadline


SEED_TENANT_KEY = "demo_seed"
SYNTHETIC_SOURCES = ("web_form", "api", "servicenow")


@dataclass(frozen=True, slots=True)
class TicketSeed:
    title: str
    description: str
    requested_service: str
    requester_department: str
    category: str | None
    priority: str


CATALOG: list[TicketSeed] = [
    TicketSeed(
        title="Synthetic onboarding request for contractor laptop",
        description="Synthetic HR request to provision accounts, laptop access, and orientation for a new contractor.",
        requested_service="hr",
        requester_department="HR",
        category="onboarding",
        priority="P2",
    ),
    TicketSeed(
        title="Synthetic payroll clarification for bonus payout",
        description="Synthetic employee question about a bonus payment showing on the mock payroll portal.",
        requested_service="hr",
        requester_department="HR",
        category="payroll_inquiry",
        priority="P3",
    ),
    TicketSeed(
        title="Synthetic access request for recruiting dashboard",
        description="Synthetic access request for an internal recruiting analytics dashboard.",
        requested_service="hr",
        requester_department="HR",
        category="access_request",
        priority="P3",
    ),
    TicketSeed(
        title="Synthetic purchase order validation for laptops",
        description="Synthetic finance ticket to validate a purchase order for replacement developer laptops.",
        requested_service="finance",
        requester_department="Finance",
        category="purchase_order",
        priority="P2",
    ),
    TicketSeed(
        title="Synthetic SAP invoice lookup discrepancy",
        description="Synthetic finance issue where the demo SAP record lookup returns mismatched vendor data.",
        requested_service="finance",
        requester_department="Finance",
        category="sap_issue",
        priority="P2",
    ),
    TicketSeed(
        title="Synthetic budget validation for training spend",
        description="Synthetic request to validate training budget availability against a demo cost center.",
        requested_service="finance",
        requester_department="Finance",
        category="budget_validation",
        priority="P3",
    ),
    TicketSeed(
        title="Synthetic production API outage on payroll gateway",
        description="Synthetic ops incident showing widespread 503 responses on the payroll gateway API.",
        requested_service="ops",
        requester_department="IT",
        category="server_issue",
        priority="P1",
    ),
    TicketSeed(
        title="Synthetic disk pressure alert on app server",
        description="Synthetic ops incident for critically low disk space on a shared application server.",
        requested_service="ops",
        requester_department="IT",
        category="disk_space",
        priority="P1",
    ),
    TicketSeed(
        title="Synthetic restart request for batch scheduler",
        description="Synthetic ops request to restart a demo-safe background scheduler after a controlled failure.",
        requested_service="ops",
        requester_department="IT",
        category="service_restart",
        priority="P2",
    ),
    TicketSeed(
        title="Synthetic VPN setup question for travel",
        description="Synthetic general support request asking for VPN setup instructions while traveling.",
        requested_service="general",
        requester_department="Operations",
        category="general_inquiry",
        priority="P3",
    ),
    TicketSeed(
        title="Synthetic ServiceNow incident lookup request",
        description="Synthetic general support request to locate a linked mock ServiceNow incident.",
        requested_service="general",
        requester_department="Support",
        category="general_inquiry",
        priority="P4",
    ),
    TicketSeed(
        title="Synthetic knowledge search for password policy",
        description="Synthetic general support request to search the knowledge base for password policy guidance.",
        requested_service="general",
        requester_department="Support",
        category="general_inquiry",
        priority="P4",
    ),
]


async def main() -> None:
    settings = get_settings()
    runtime_config = settings.load_runtime_config()
    session_factory = get_session_factory()

    async with session_factory() as session:
        existing_count = await session.scalar(
            select(func.count(Ticket.id)).where(Ticket.tenant_key == SEED_TENANT_KEY)
        )
        if existing_count:
            print(f"Seed data already present for tenant_key={SEED_TENANT_KEY}. Skipping.")
            return

        now = datetime.now(UTC)
        tickets: list[Ticket] = []
        resolved_tickets: list[Ticket] = []

        for index in range(36):
            seed = CATALOG[index % len(CATALOG)]
            created_at = now - timedelta(days=index % 12, hours=index * 2)
            status = _derive_status(index)
            route = route_ticket(
                category=seed.category,
                requester_department=seed.requester_department,
                routing_rules=runtime_config.routing_rules,
            )
            classification_source, manual_override = _derive_classification(index)

            ticket = Ticket(
                tenant_key=SEED_TENANT_KEY,
                source_system=SYNTHETIC_SOURCES[index % len(SYNTHETIC_SOURCES)],
                source_record_id=f"SEED-{index + 1:03d}",
                idempotency_key=f"seed-idem-{index + 1:03d}",
                correlation_id=f"seed-corr-{index + 1:03d}",
                requester_name=f"Synthetic User {index + 1:02d}",
                requester_email=f"synthetic.user{index + 1:02d}@example.test",
                requester_employee_id=f"EMP-{index + 1:04d}",
                requester_department=seed.requester_department,
                title=seed.title,
                description=seed.description,
                requested_service=seed.requested_service,
                category=seed.category,
                subcategory="demo",
                priority=seed.priority,
                classification_source=classification_source,
                severity_reason="Synthetic demo routing decision.",
                assigned_team=route.assigned_team,
                assigned_module=route.assigned_module,
                status=status,
                manual_override=manual_override,
                routing_policy_version=runtime_config.routing_rules.version,
                created_at=created_at,
                updated_at=created_at,
            )

            first_response_at, resolved_at = _derive_timestamps(ticket, created_at)
            ticket.first_response_at = first_response_at
            ticket.resolved_at = resolved_at
            if status == TicketStatus.RESOLVED:
                ticket.resolution_code = "synthetic_resolution"
                ticket.resolution_summary = "Synthetic resolution summary for demo reporting."
                resolved_tickets.append(ticket)

            session.add(ticket)
            await session.flush()
            tickets.append(ticket)

            sla = compute_sla_deadline(
                priority=ticket.priority or "P3",
                created_at=created_at,
                sla_config=runtime_config.sla_config,
            )
            response_breached_at, resolution_breached_at = _derive_breaches(status, now)
            deadline = SLADeadline(
                ticket_id=ticket.id,
                policy_version=sla.policy_version,
                response_due_at=sla.response_due_at,
                resolution_due_at=sla.resolution_due_at,
                response_breached_at=response_breached_at,
                resolution_breached_at=resolution_breached_at,
                escalation_level=1 if response_breached_at or resolution_breached_at else 0,
                last_evaluated_at=now,
            )
            ticket.response_due_at = deadline.response_due_at
            ticket.resolution_due_at = deadline.resolution_due_at
            session.add(deadline)

            session.add_all(_build_audit_events(ticket, created_at))
            session.add(_build_workflow_run(ticket, created_at))

            ai_decision = _build_ai_decision(ticket, index, created_at)
            if ai_decision is not None:
                session.add(ai_decision)

            module_execution = _build_module_execution(ticket, index, created_at)
            if module_execution is not None:
                session.add(module_execution)

            external_link = _build_external_link(ticket, index, now)
            if external_link is not None:
                session.add(external_link)

        for offset, ticket in enumerate(resolved_tickets[:6], start=1):
            session.add(
                KnowledgeArticle(
                    title=f"Synthetic KB Article {offset}: {ticket.title}",
                    summary="Synthetic summary generated for demo dashboard reporting.",
                    body=(
                        "This is synthetic knowledge content created for demo purposes only. "
                        "It describes the mocked remediation path used in the seed dataset."
                    ),
                    category=ticket.category or "general_inquiry",
                    source_ticket_id=ticket.id,
                    draft_status="draft" if offset % 2 else "published",
                    created_by="seed_script",
                    published_at=now if offset % 2 == 0 else None,
                    created_at=now - timedelta(days=offset),
                )
            )

        await session.commit()

    print(f"Inserted {len(tickets)} synthetic tickets for demo reporting.")


def _derive_status(index: int) -> TicketStatus:
    if index % 11 == 0:
        return TicketStatus.MANUAL_REVIEW
    if index % 7 == 0:
        return TicketStatus.ESCALATED
    if index % 3 == 0:
        return TicketStatus.RESOLVED
    if index % 2 == 0:
        return TicketStatus.IN_PROGRESS
    return TicketStatus.NEW


def _derive_classification(index: int) -> tuple[ClassificationSource, bool]:
    if index % 5 == 0:
        return ClassificationSource.MANUAL, True
    if index % 2 == 0:
        return ClassificationSource.AI, False
    return ClassificationSource.RULE, False


def _derive_timestamps(
    ticket: Ticket,
    created_at: datetime,
) -> tuple[datetime | None, datetime | None]:
    first_response_at: datetime | None = None
    resolved_at: datetime | None = None
    if ticket.status in {TicketStatus.IN_PROGRESS, TicketStatus.RESOLVED, TicketStatus.MANUAL_REVIEW}:
        first_response_at = created_at + timedelta(minutes=25)
    if ticket.status == TicketStatus.RESOLVED:
        resolved_at = created_at + timedelta(hours=3)
    return first_response_at, resolved_at


def _derive_breaches(
    status: TicketStatus,
    now: datetime,
) -> tuple[datetime | None, datetime | None]:
    if status == TicketStatus.ESCALATED:
        return now - timedelta(hours=4), None
    if status == TicketStatus.MANUAL_REVIEW:
        return now - timedelta(hours=12), now - timedelta(hours=2)
    return None, None


def _build_audit_events(ticket: Ticket, created_at: datetime) -> list[TicketEvent]:
    events = [
        TicketEvent(
            ticket_id=ticket.id,
            event_type="ticket.created",
            actor_type="system",
            actor_id="seed_script",
            correlation_id=ticket.correlation_id,
            message="Synthetic ticket created.",
            payload_json={"status": TicketStatus.NEW.value, "source_system": ticket.source_system},
            visibility=EventVisibility.INTERNAL,
            created_at=created_at,
        ),
        TicketEvent(
            ticket_id=ticket.id,
            event_type="ticket.classified",
            actor_type="system",
            actor_id="seed_script",
            correlation_id=ticket.correlation_id,
            message="Synthetic classification stored.",
            payload_json={
                "category": ticket.category,
                "priority": ticket.priority,
                "classification_source": ticket.classification_source.value if ticket.classification_source else None,
            },
            visibility=EventVisibility.INTERNAL,
            created_at=created_at + timedelta(minutes=2),
        ),
        TicketEvent(
            ticket_id=ticket.id,
            event_type="ticket.routed",
            actor_type="system",
            actor_id="seed_script",
            correlation_id=ticket.correlation_id,
            message="Synthetic routing stored.",
            payload_json={"assigned_team": ticket.assigned_team, "assigned_module": ticket.assigned_module},
            visibility=EventVisibility.INTERNAL,
            created_at=created_at + timedelta(minutes=4),
        ),
    ]

    if ticket.status != TicketStatus.NEW:
        events.append(
            TicketEvent(
                ticket_id=ticket.id,
                event_type="ticket.status_changed",
                actor_type="system",
                actor_id="seed_script",
                correlation_id=ticket.correlation_id,
                message=f"Synthetic status moved to {ticket.status.value}.",
                payload_json={"from_status": TicketStatus.ROUTED.value, "to_status": ticket.status.value},
                visibility=EventVisibility.INTERNAL,
                created_at=created_at + timedelta(minutes=10),
            )
        )

    if ticket.status in {TicketStatus.ESCALATED, TicketStatus.MANUAL_REVIEW}:
        events.append(
            TicketEvent(
                ticket_id=ticket.id,
                event_type="ticket.escalated",
                actor_type="system",
                actor_id="seed_script",
                correlation_id=ticket.correlation_id,
                message="Synthetic SLA breach escalation recorded.",
                payload_json={"status": ticket.status.value},
                visibility=EventVisibility.INTERNAL,
                created_at=created_at + timedelta(hours=1),
            )
        )

    if ticket.status == TicketStatus.RESOLVED:
        events.append(
            TicketEvent(
                ticket_id=ticket.id,
                event_type="ticket.resolution_summary_generated",
                actor_type="system",
                actor_id="seed_script",
                correlation_id=ticket.correlation_id,
                message="Synthetic resolution summary generated.",
                payload_json={"resolution_summary": ticket.resolution_summary},
                visibility=EventVisibility.INTERNAL,
                created_at=created_at + timedelta(hours=3),
            )
        )

    return events


def _build_ai_decision(ticket: Ticket, index: int, created_at: datetime) -> AIDecision | None:
    if ticket.classification_source != ClassificationSource.AI:
        return None
    confidence = 0.72 + ((index % 5) * 0.05)
    return AIDecision(
        ticket_id=ticket.id,
        decision_type=DecisionType.CLASSIFICATION,
        model_name="claude-sonnet-4-20250514",
        prompt_version="seed-v1",
        input_hash=f"seed-hash-{index + 1:03d}",
        redacted_input="Synthetic redacted input for demo classification.",
        output_json={
            "category": ticket.category,
            "priority": ticket.priority,
            "reasoning": "Synthetic AI classification output for demo data.",
        },
        confidence=round(min(confidence, 0.96), 2),
        accepted=True,
        reviewed_by=None,
        created_at=created_at + timedelta(minutes=3),
    )


def _build_module_execution(ticket: Ticket, index: int, created_at: datetime) -> ModuleExecution | None:
    if ticket.status == TicketStatus.NEW:
        return None

    if ticket.status == TicketStatus.MANUAL_REVIEW:
        status = ModuleExecutionStatus.MANUAL_REVIEW
    elif ticket.status == TicketStatus.ESCALATED:
        status = ModuleExecutionStatus.FAILED
    else:
        status = ModuleExecutionStatus.COMPLETED

    return ModuleExecution(
        ticket_id=ticket.id,
        command_id=f"seed-cmd-{index + 1:03d}",
        module=ticket.assigned_module or "general",
        action=_module_action(ticket),
        status=status,
        attempt=1,
        requested_by="seed_script",
        started_at=created_at + timedelta(minutes=15),
        finished_at=created_at + timedelta(minutes=20),
        duration_ms=300000,
        external_reference=f"seed-ref-{index + 1:03d}",
        result_json={"synthetic": True, "ticket_status": ticket.status.value},
        error_code="synthetic_failure" if status == ModuleExecutionStatus.FAILED else None,
    )


def _build_external_link(ticket: Ticket, index: int, now: datetime) -> ExternalTicketLink | None:
    if index % 4 != 0:
        return None
    if ticket.source_system == "servicenow":
        return ExternalTicketLink(
            ticket_id=ticket.id,
            system_name="servicenow",
            external_id=f"SEED-SN-{index + 1:04d}",
            direction="inbound",
            sync_state="synced",
            remote_version=f"INC{index + 1:07d}",
            last_sync_at=now - timedelta(minutes=index),
        )
    return ExternalTicketLink(
        ticket_id=ticket.id,
        system_name="servicenow",
        external_id=f"SEED-SN-{index + 1:04d}",
        direction="outbound",
        sync_state="synced",
        remote_version=f"INC{index + 1:07d}",
        last_sync_at=now - timedelta(minutes=index),
    )


def _build_workflow_run(ticket: Ticket, created_at: datetime) -> WorkflowRun:
    status = "failed" if ticket.status == TicketStatus.ESCALATED else "completed"
    return WorkflowRun(
        ticket_id=ticket.id,
        workflow_name="ticket_processing",
        status=status,
        attempt=1,
        started_at=created_at + timedelta(minutes=5),
        finished_at=created_at + timedelta(minutes=25),
        duration_ms=1200000,
        error_code="synthetic_failure" if status == "failed" else None,
        correlation_id=ticket.correlation_id,
    )


def _module_action(ticket: Ticket) -> str:
    action_map = {
        "hr": "onboard_employee" if ticket.category == "onboarding" else "payroll_inquiry",
        "finance": "validate_purchase_order" if ticket.category == "purchase_order" else "check_budget",
        "ops": "health_check" if ticket.category == "server_issue" else "remediate",
        "general": "search_kb",
    }
    return action_map.get(ticket.assigned_module or "general", "search_kb")


if __name__ == "__main__":
    asyncio.run(main())
