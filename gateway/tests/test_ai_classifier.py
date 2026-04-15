from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models.ai_decision import AIDecision
from app.models.ticket import ClassificationSource, Ticket, TicketStatus
from app.schemas.ai import AIClassificationResult
from app.services.ai_classifier import ai_classify_ticket
from app.services.ticket_intake import classify_ticket_with_fallback


def _build_ticket() -> Ticket:
    return Ticket(
        source_system="api",
        source_record_id="SRC-AI-1",
        idempotency_key="idem-ai-1",
        correlation_id="corr-ai-1",
        requester_name="Taylor Admin",
        requester_email="taylor.admin@example.com",
        requester_department="IT",
        title="Server unavailable",
        description="urgent production down with 503 responses",
        requested_service="ops",
        status=TicketStatus.NEW,
    )


@pytest.mark.anyio
async def test_ai_classify_ticket_parses_mocked_openai_response(
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    class FakeChatCompletions:
        async def create(self, **_: object):
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=(
                                '{"category":"server_issue","subcategory":"web","priority":"P1",'
                                '"confidence":0.91,"reasoning":"Production outage indicators detected."}'
                            )
                        )
                    )
                ]
            )

    class FakeOpenAIClient:
        def __init__(self, api_key: str):
            self.api_key = api_key
            self.chat = SimpleNamespace(completions=FakeChatCompletions())

    import app.services.ai_classifier as ai_classifier_service

    monkeypatch.setattr(
        ai_classifier_service,
        "openai",
        SimpleNamespace(AsyncOpenAI=FakeOpenAIClient),
    )

    result = await ai_classify_ticket(
        title="Server unavailable",
        description="urgent production down with 503 responses",
        requested_service="ops",
        requester_department="IT",
    )

    assert result.category == "server_issue"
    assert result.priority == "P1"
    assert result.confidence == pytest.approx(0.91)


@pytest.mark.anyio
async def test_classify_ticket_with_high_confidence_uses_ai_result(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    ticket = _build_ticket()
    db_session.add(ticket)
    await db_session.flush()

    async def _fake_ai_classify_ticket(**_: object) -> AIClassificationResult:
        return AIClassificationResult(
            category="general_inquiry",
            subcategory="faq",
            priority="P2",
            confidence=0.88,
            reasoning="This reads like a general support question.",
            model_name="gpt-4.1-mini",
            prompt_version="v1",
        )

    import app.services.ticket_intake as ticket_intake_service

    monkeypatch.setattr(ticket_intake_service, "ai_classify_ticket", _fake_ai_classify_ticket)

    result = await classify_ticket_with_fallback(session=db_session, ticket=ticket)
    decisions = (await db_session.scalars(select(AIDecision))).all()

    assert ticket.classification_source == ClassificationSource.AI
    assert ticket.category == "general_inquiry"
    assert ticket.priority == "P2"
    assert result["payload"]["classification_source"] == "ai"
    assert len(decisions) == 1
    assert decisions[0].accepted is True
    assert decisions[0].input_hash
    assert "[EMAIL]" in decisions[0].redacted_input
    assert "[NAME]" in decisions[0].redacted_input


@pytest.mark.anyio
async def test_classify_ticket_with_low_confidence_falls_back_to_rules(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    ticket = _build_ticket()
    db_session.add(ticket)
    await db_session.flush()

    async def _fake_ai_classify_ticket(**_: object) -> AIClassificationResult:
        return AIClassificationResult(
            category="general_inquiry",
            subcategory=None,
            priority="P4",
            confidence=0.2,
            reasoning="Low confidence response.",
            model_name="gpt-4.1-mini",
            prompt_version="v1",
        )

    import app.services.ticket_intake as ticket_intake_service

    monkeypatch.setattr(ticket_intake_service, "ai_classify_ticket", _fake_ai_classify_ticket)

    result = await classify_ticket_with_fallback(session=db_session, ticket=ticket)
    decision = (await db_session.scalars(select(AIDecision))).one()

    assert ticket.classification_source == ClassificationSource.RULE
    assert ticket.category == "server_issue"
    assert ticket.priority == "P1"
    assert result["payload"]["fallback_reason"] == "low_confidence"
    assert decision.accepted is False


@pytest.mark.anyio
async def test_classify_ticket_with_api_failure_falls_back_to_rules_and_logs_decision(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    ticket = _build_ticket()
    db_session.add(ticket)
    await db_session.flush()

    async def _failing_ai_classify_ticket(**_: object) -> AIClassificationResult:
        raise RuntimeError("OpenAI request failed")

    import app.services.ticket_intake as ticket_intake_service

    monkeypatch.setattr(ticket_intake_service, "ai_classify_ticket", _failing_ai_classify_ticket)

    result = await classify_ticket_with_fallback(session=db_session, ticket=ticket)
    decision = (await db_session.scalars(select(AIDecision))).one()

    assert ticket.classification_source == ClassificationSource.RULE
    assert ticket.category == "server_issue"
    assert result["payload"]["fallback_reason"] == "error"
    assert decision.accepted is False
    assert decision.output_json["error"] == "OpenAI request failed"
