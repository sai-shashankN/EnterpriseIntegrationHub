from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models.ai_decision import AIDecision
from app.models.event import TicketEvent
from app.models.ticket import Ticket, TicketStatus
from app.services.ai_summarizer import generate_resolution_summary
from app.services.resolution_workflow import _generate_resolution_artifacts


def _build_resolved_ticket(category: str | None = None) -> Ticket:
    ticket = Ticket(
        source_system="api",
        source_record_id="SRC-SUMMARY-1",
        idempotency_key="idem-summary-1",
        correlation_id="corr-summary-1",
        requester_name="Jamie Doe",
        requester_email="jamie.doe@example.com",
        requester_department="IT",
        title="Application outage",
        description="The finance portal was unavailable for several users.",
        requested_service="ops",
        category=category,
        status=TicketStatus.RESOLVED,
    )
    return ticket


@pytest.mark.anyio
async def test_generate_resolution_summary_returns_string(
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    class FakeChatCompletions:
        async def create(self, **_: object):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Restart completed and service stabilized."))]
            )

    class FakeOpenAIClient:
        def __init__(self, api_key: str):
            self.api_key = api_key
            self.chat = SimpleNamespace(completions=FakeChatCompletions())

    import app.services.ai_summarizer as ai_summarizer_service

    monkeypatch.setattr(
        ai_summarizer_service,
        "openai",
        SimpleNamespace(AsyncOpenAI=FakeOpenAIClient),
    )

    summary = await generate_resolution_summary(
        title="Application outage",
        description="Users could not access the portal.",
        events=[{"event_type": "ticket.status_changed", "message": "Resolved."}],
    )

    assert isinstance(summary, str)
    assert "service" in summary.lower()


@pytest.mark.anyio
async def test_resolution_summary_generation_logs_ai_decision(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    class FakeChatCompletions:
        async def create(self, **_: object):
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(message=SimpleNamespace(content="The issue was resolved after the service restart."))
                ]
            )

    class FakeOpenAIClient:
        def __init__(self, api_key: str):
            self.api_key = api_key
            self.chat = SimpleNamespace(completions=FakeChatCompletions())

    import app.services.ai_summarizer as ai_summarizer_service

    monkeypatch.setattr(
        ai_summarizer_service,
        "openai",
        SimpleNamespace(AsyncOpenAI=FakeOpenAIClient),
    )

    ticket = _build_resolved_ticket()
    db_session.add(ticket)
    await db_session.flush()
    db_session.add(
        TicketEvent(
            ticket_id=ticket.id,
            event_type="ticket.status_changed",
            actor_type="system",
            actor_id="gateway",
            correlation_id=ticket.correlation_id,
            message="Ticket status changed to resolved.",
            payload_json={"to_status": "resolved"},
        )
    )
    await db_session.commit()

    await _generate_resolution_artifacts(ticket.id)

    db_session.expire_all()
    await db_session.refresh(ticket)
    decisions = (
        await db_session.scalars(select(AIDecision).where(AIDecision.ticket_id == ticket.id))
    ).all()

    assert ticket.resolution_summary == "The issue was resolved after the service restart."
    assert len(decisions) == 1
    assert decisions[0].decision_type.value == "summary"
    assert decisions[0].accepted is True
