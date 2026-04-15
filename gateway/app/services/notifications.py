from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import RuntimeConfig, get_settings
from app.models.ticket import Ticket


logger = logging.getLogger(__name__)


async def send_notification(
    channel: str,
    recipient: str,
    subject: str,
    message: str,
    correlation_id: str,
    metadata: dict | None = None,
) -> bool:
    normalized_channel = (channel or "log").strip().lower()
    notification_payload = {
        "channel": normalized_channel,
        "recipient": recipient,
        "subject": subject,
        "message": message,
        "correlation_id": correlation_id,
        "metadata": metadata or {},
    }

    if normalized_channel == "slack":
        return await _send_slack_notification(notification_payload)
    if normalized_channel == "discord":
        return await _send_discord_notification(notification_payload)
    if normalized_channel == "email":
        _log_notification("notification.email", notification_payload)
        return True

    _log_notification("notification.log", notification_payload)
    return True


async def notify_ticket_created(ticket: Ticket) -> bool:
    settings = get_settings()
    recipient = ticket.assigned_team or "unassigned_team"
    return await send_notification(
        channel=settings.notification_channel,
        recipient=recipient,
        subject=f"New ticket assigned: {ticket.title}",
        message=(
            f"Ticket {ticket.id} was created with priority {ticket.priority or 'P3'} "
            f"and routed to module {ticket.assigned_module or 'unassigned'}."
        ),
        correlation_id=ticket.correlation_id,
        metadata={
            "ticket_id": str(ticket.id),
            "status": ticket.status.value,
            "assigned_team": ticket.assigned_team,
            "assigned_module": ticket.assigned_module,
            "event_type": "ticket.created",
        },
    )


async def notify_ticket_resolved(ticket: Ticket) -> bool:
    settings = get_settings()
    return await send_notification(
        channel=settings.notification_channel,
        recipient=ticket.requester_email,
        subject=f"Ticket resolved: {ticket.title}",
        message=(
            f"Ticket {ticket.id} has been resolved"
            + (f" with code {ticket.resolution_code}." if ticket.resolution_code else ".")
        ),
        correlation_id=ticket.correlation_id,
        metadata={
            "ticket_id": str(ticket.id),
            "status": ticket.status.value,
            "resolution_code": ticket.resolution_code,
            "event_type": "ticket.resolved",
        },
    )


async def notify_ticket_escalated(
    *,
    ticket: Ticket,
    escalation_target: str,
    breach_types: list[str],
    escalation_level: int,
) -> bool:
    settings = get_settings()
    recipient = escalation_target if escalation_target not in {"", "none"} else f"{ticket.assigned_team or 'team'}_lead"
    return await send_notification(
        channel=settings.notification_channel,
        recipient=recipient,
        subject=f"Ticket escalated: {ticket.title}",
        message=(
            f"Ticket {ticket.id} escalated to level {escalation_level}. "
            f"Detected SLA breaches: {', '.join(breach_types)}."
        ),
        correlation_id=ticket.correlation_id,
        metadata={
            "ticket_id": str(ticket.id),
            "status": ticket.status.value,
            "assigned_team": ticket.assigned_team,
            "assigned_module": ticket.assigned_module,
            "escalation_level": escalation_level,
            "breach_types": breach_types,
            "event_type": "ticket.escalated",
        },
    )


async def notify_sla_breach(
    *,
    ticket: Ticket,
    runtime_config: RuntimeConfig,
    breach_types: list[str],
    escalation_level: int,
) -> list[bool]:
    settings = get_settings()
    policy = runtime_config.sla_config.policies.get(ticket.priority or "P3") or runtime_config.sla_config.policies["P3"]
    recipients = [f"{ticket.assigned_team or 'team'}_lead"]
    if policy.escalation_target not in {"", "none"}:
        recipients.append(policy.escalation_target)

    results: list[bool] = []
    for recipient in dict.fromkeys(recipients):
        results.append(
            await send_notification(
                channel=settings.notification_channel,
                recipient=recipient,
                subject=f"SLA breach detected: {ticket.title}",
                message=(
                    f"Ticket {ticket.id} exceeded {', '.join(breach_types)} SLA targets. "
                    f"Current escalation level: {escalation_level}."
                ),
                correlation_id=ticket.correlation_id,
                metadata={
                    "ticket_id": str(ticket.id),
                    "status": ticket.status.value,
                    "assigned_team": ticket.assigned_team,
                    "assigned_module": ticket.assigned_module,
                    "escalation_level": escalation_level,
                    "breach_types": breach_types,
                    "event_type": "ticket.sla_breach",
                },
            )
        )
    return results


async def _send_slack_notification(notification_payload: dict[str, Any]) -> bool:
    settings = get_settings()
    if not settings.slack_webhook_url:
        if settings.discord_webhook_url:
            _log_notification("notification.slack_fallback_to_discord", notification_payload)
            return await _send_discord_notification(
                {
                    **notification_payload,
                    "channel": "discord",
                }
            )
        _log_notification("notification.slack_fallback", notification_payload)
        return True

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(
                settings.slack_webhook_url,
                json={
                    "text": (
                        f"[{notification_payload['recipient']}] "
                        f"{notification_payload['subject']}\n{notification_payload['message']}"
                    ),
                    "metadata": notification_payload["metadata"],
                },
            )
            response.raise_for_status()
    except Exception:
        logger.exception(
            "notification.slack_failed",
            extra={
                "hub_module": "gateway",
                "action": "notification_dispatch",
                "channel": "slack",
                "correlation_id": notification_payload["correlation_id"],
            },
        )
        return False

    logger.info(
        "notification.slack_sent",
        extra={
            "hub_module": "gateway",
            "action": "notification_dispatch",
            "channel": "slack",
            "recipient": notification_payload["recipient"],
            "correlation_id": notification_payload["correlation_id"],
        },
    )
    return True


async def _send_discord_notification(notification_payload: dict[str, Any]) -> bool:
    settings = get_settings()
    if not settings.discord_webhook_url:
        _log_notification("notification.discord_fallback", notification_payload)
        return True

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(
                settings.discord_webhook_url,
                json={
                    "content": (
                        f"**{notification_payload['subject']}**\n"
                        f"Recipient: `{notification_payload['recipient']}`\n"
                        f"{notification_payload['message']}\n"
                        f"Correlation ID: `{notification_payload['correlation_id']}`"
                    ),
                },
            )
            response.raise_for_status()
    except Exception:
        logger.exception(
            "notification.discord_failed",
            extra={
                "hub_module": "gateway",
                "action": "notification_dispatch",
                "channel": "discord",
                "correlation_id": notification_payload["correlation_id"],
            },
        )
        return False

    logger.info(
        "notification.discord_sent",
        extra={
            "hub_module": "gateway",
            "action": "notification_dispatch",
            "channel": "discord",
            "recipient": notification_payload["recipient"],
            "correlation_id": notification_payload["correlation_id"],
        },
    )
    return True


def _log_notification(event_name: str, notification_payload: dict[str, Any]) -> None:
    logger.info(
        event_name,
        extra={
            "hub_module": "gateway",
            "action": "notification_dispatch",
            "channel": notification_payload["channel"],
            "recipient": notification_payload["recipient"],
            "subject": notification_payload["subject"],
            "notification_body": notification_payload["message"],
            "correlation_id": notification_payload["correlation_id"],
            "metadata": notification_payload["metadata"],
        },
    )
