from __future__ import annotations

import json
import re
from typing import Any

from app.config import get_settings
from app.schemas.ai import KBDraftResult

try:
    import openai
except ImportError:  # pragma: no cover - dependency is declared but may be absent in local tooling.
    openai = None


KB_DRAFT_SYSTEM_PROMPT = (
    "Write a knowledge base article for IT support. Include: Problem Description, "
    "Root Cause (if determinable), Solution Steps, and Prevention Tips. "
    "Return JSON only with fields: article_title, summary, body, category."
)


async def draft_kb_article(
    *,
    title: str,
    description: str,
    resolution_summary: str,
    category: str,
    model_name: str = "gpt-4.1-mini",
) -> KBDraftResult:
    settings = get_settings()
    if openai is None:
        raise RuntimeError("OpenAI SDK is not installed.")
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured.")

    client = openai.AsyncOpenAI(api_key=settings.openai_api_key)
    response = await client.chat.completions.create(
        model=model_name,
        temperature=0,
        max_tokens=900,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": KB_DRAFT_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Ticket title: {title}\n"
                    f"Ticket description: {description}\n"
                    f"Resolution summary: {resolution_summary}\n"
                    f"Category: {category}\n"
                ),
            }
        ],
    )

    payload = _extract_json_object(_extract_text(response))
    return KBDraftResult.model_validate(payload)


def _extract_text(response: Any) -> str:
    choices = getattr(response, "choices", None)
    if isinstance(choices, list) and choices:
        first_choice = choices[0]
        message = getattr(first_choice, "message", None)
        if message is None and isinstance(first_choice, dict):
            message = first_choice.get("message")
        if message is not None:
            content = getattr(message, "content", None)
            if content is None and isinstance(message, dict):
                content = message.get("content")
            if isinstance(content, str):
                return content
    return str(response)


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    fenced_match = re.search(r"```json\s*(\{.*?\})\s*```", raw_text, re.DOTALL)
    if fenced_match:
        return json.loads(fenced_match.group(1))

    object_match = re.search(r"\{.*\}", raw_text, re.DOTALL)
    if object_match:
        return json.loads(object_match.group(0))

    return json.loads(raw_text)
