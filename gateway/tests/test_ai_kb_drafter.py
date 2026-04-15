from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models.knowledge import KnowledgeArticle
from app.models.ticket import Ticket, TicketStatus
from app.schemas.ai import KBDraftResult
from app.services.ai_kb_drafter import draft_kb_article
from app.services.resolution_workflow import _generate_resolution_artifacts


@pytest.mark.anyio
async def test_draft_kb_article_returns_structured_draft(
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
                                '{"article_title":"Restarting the Finance Portal","summary":"How to restore the portal.",'
                                '"body":"# Problem Description\\nPortal outage.\\n# Solution Steps\\n1. Restart service.",'
                                '"category":"server_issue"}'
                            )
                        )
                    )
                ]
            )

    class FakeOpenAIClient:
        def __init__(self, api_key: str):
            self.api_key = api_key
            self.chat = SimpleNamespace(completions=FakeChatCompletions())

    import app.services.ai_kb_drafter as kb_drafter_service

    monkeypatch.setattr(
        kb_drafter_service,
        "openai",
        SimpleNamespace(AsyncOpenAI=FakeOpenAIClient),
    )

    result = await draft_kb_article(
        title="Finance portal outage",
        description="Users could not access the portal.",
        resolution_summary="Restarting the service restored access.",
        category="server_issue",
    )

    assert isinstance(result, KBDraftResult)
    assert result.article_title == "Restarting the Finance Portal"
    assert result.category == "server_issue"


@pytest.mark.anyio
async def test_resolution_artifacts_store_kb_article_draft(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
    reset_settings_cache,
) -> None:
    del reset_settings_cache
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    async def _fake_generate_resolution_summary(**_: object) -> str:
        return "Restarting the affected service restored availability."

    async def _fake_draft_kb_article(**_: object) -> KBDraftResult:
        return KBDraftResult(
            article_title="Finance Portal Recovery Steps",
            summary="Draft article for restoring the finance portal.",
            body="# Problem Description\nFinance portal outage.\n# Solution Steps\n1. Restart service.",
            category="server_issue",
        )

    import app.services.resolution_workflow as resolution_workflow_service

    monkeypatch.setattr(
        resolution_workflow_service,
        "generate_resolution_summary",
        _fake_generate_resolution_summary,
    )
    monkeypatch.setattr(
        resolution_workflow_service,
        "draft_kb_article",
        _fake_draft_kb_article,
    )

    ticket = Ticket(
        source_system="api",
        source_record_id="SRC-KB-1",
        idempotency_key="idem-kb-1",
        correlation_id="corr-kb-1",
        requester_name="Alex Support",
        requester_email="alex.support@example.com",
        requester_department="IT",
        title="Finance portal outage",
        description="Users could not access the portal.",
        requested_service="ops",
        category="server_issue",
        status=TicketStatus.RESOLVED,
    )
    db_session.add(ticket)
    await db_session.commit()
    ticket_id = ticket.id

    await _generate_resolution_artifacts(ticket_id)

    db_session.expire_all()
    articles = (
        await db_session.scalars(select(KnowledgeArticle).where(KnowledgeArticle.source_ticket_id == ticket_id))
    ).all()

    assert len(articles) == 1
    assert articles[0].title == "Finance Portal Recovery Steps"
    assert articles[0].draft_status == "draft"
