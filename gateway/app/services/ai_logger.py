from __future__ import annotations

import hashlib
import re
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_decision import AIDecision, DecisionType


EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
LABELED_NAME_PATTERN = re.compile(
    r"\b(requester_name|requester|name)\s*:\s*[A-Z][A-Za-z' -]+(?:\s+[A-Z][A-Za-z' -]+){0,3}\b"
)
FULL_NAME_PATTERN = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}\b")


async def log_ai_decision(
    session: AsyncSession,
    ticket_id: UUID,
    decision_type: str,
    model_name: str,
    prompt_version: str,
    input_text: str,
    output_json: dict,
    confidence: float,
    accepted: bool,
) -> AIDecision:
    ai_decision = AIDecision(
        ticket_id=ticket_id,
        decision_type=DecisionType(decision_type),
        model_name=model_name,
        prompt_version=prompt_version,
        input_hash=hashlib.sha256(input_text.encode("utf-8")).hexdigest(),
        redacted_input=_redact_input(input_text),
        output_json=output_json,
        confidence=confidence,
        accepted=accepted,
    )
    session.add(ai_decision)
    await session.flush()
    return ai_decision


def _redact_input(input_text: str) -> str:
    redacted = EMAIL_PATTERN.sub("[EMAIL]", input_text)
    redacted = LABELED_NAME_PATTERN.sub(lambda match: f"{match.group(1)}: [NAME]", redacted)
    redacted = FULL_NAME_PATTERN.sub("[NAME]", redacted)
    return redacted[:500]
