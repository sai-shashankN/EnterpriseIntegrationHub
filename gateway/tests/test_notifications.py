from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.models.sla import SLADeadline
from app.models.ticket import ClassificationSource, Ticket, TicketStatus
from app.services.notifications import send_notification
from app.services.sla_monitor import check_sla_breaches


@pytest.mark.anyio
async def test_log_notification_records_correctly(caplog) -> None:
    caplog.clear()
    with caplog.at_level("INFO"):
        result = await send_notification(
            channel="log",
            recipient="ops_it",
            subject="Synthetic ticket created",
            message="Synthetic notification body.",
            correlation_id="corr-log-1",
            metadata={"ticket_id": "T-1"},
        )

    assert result is True
    assert any(record.message == "notification.log" for record in caplog.records)
    assert any(getattr(record, "recipient", None) == "ops_it" for record in caplog.records)


@pytest.mark.anyio
async def test_slack_notification_uses_webhook(
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://example.test/slack")

    calls: list[dict[str, object]] = []

    class _FakeResponse:
        def raise_for_status(self) -> None:
            return None

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def post(self, url: str, json: dict[str, object]):
            calls.append({"url": url, "json": json})
            return _FakeResponse()

    monkeypatch.setattr("app.services.notifications.httpx.AsyncClient", _FakeAsyncClient)

    result = await send_notification(
        channel="slack",
        recipient="ops_manager",
        subject="Synthetic escalation",
        message="Synthetic escalation body.",
        correlation_id="corr-slack-1",
    )

    assert result is True
    assert calls[0]["url"] == "https://example.test/slack"


@pytest.mark.anyio
async def test_slack_notification_falls_back_to_discord_webhook(
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.example/webhook")

    calls: list[dict[str, object]] = []

    class _FakeResponse:
        def raise_for_status(self) -> None:
            return None

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def post(self, url: str, json: dict[str, object]):
            calls.append({"url": url, "json": json})
            return _FakeResponse()

    monkeypatch.setattr("app.services.notifications.httpx.AsyncClient", _FakeAsyncClient)

    result = await send_notification(
        channel="slack",
        recipient="ops_manager",
        subject="Synthetic escalation",
        message="Synthetic escalation body.",
        correlation_id="corr-discord-1",
    )

    assert result is True
    assert calls[0]["url"] == "https://discord.example/webhook"
    assert "Synthetic escalation" in str(calls[0]["json"])


@pytest.mark.anyio
async def test_notification_on_escalation(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    ticket = Ticket(
        source_system="api",
        source_record_id="SRC-NOTIFY-1",
        idempotency_key="idem-notify-1",
        correlation_id="corr-notify-1",
        requester_name="Synthetic User",
        requester_email="synthetic.user@example.test",
        requester_department="IT",
        title="Synthetic escalation candidate",
        description="Synthetic overdue ticket.",
        requested_service="ops",
        category="server_issue",
        priority="P1",
        classification_source=ClassificationSource.RULE,
        assigned_team="ops_it",
        assigned_module="ops",
        status=TicketStatus.IN_PROGRESS,
        response_due_at=now - timedelta(minutes=15),
        resolution_due_at=now + timedelta(hours=1),
        created_at=now - timedelta(hours=1),
        updated_at=now - timedelta(hours=1),
    )
    db_session.add(ticket)
    await db_session.flush()
    db_session.add(
        SLADeadline(
            ticket_id=ticket.id,
            policy_version="1.0",
            response_due_at=ticket.response_due_at,
            resolution_due_at=ticket.resolution_due_at,
            escalation_level=0,
            last_evaluated_at=now - timedelta(hours=1),
        )
    )
    await db_session.commit()

    sent_notifications: list[dict[str, object]] = []

    async def _fake_send_notification(**kwargs: object) -> bool:
        sent_notifications.append(dict(kwargs))
        return True

    monkeypatch.setattr("app.services.notifications.send_notification", _fake_send_notification)

    await check_sla_breaches()

    recipients = {item["recipient"] for item in sent_notifications}
    assert "ops_manager" in recipients
    assert "ops_it_lead" in recipients
