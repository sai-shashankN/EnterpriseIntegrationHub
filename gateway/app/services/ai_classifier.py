from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError

from app.config import get_settings
from app.schemas.ai import AIClassificationResult, VALID_CATEGORIES

try:
    import openai
except ImportError:  # pragma: no cover - dependency is declared but may be absent in local tooling.
    openai = None


CLASSIFIER_SYSTEM_PROMPT = (
    "You are an IT service desk classifier. Given a ticket title and description, "
    "classify it into exactly one category and assign a priority. "
    f"Valid categories: {', '.join(VALID_CATEGORIES)}. "
    "Return JSON only with fields: category, subcategory, priority, confidence, reasoning."
)


async def ai_classify_ticket(
    *,
    title: str,
    description: str,
    requested_service: str,
    requester_department: str,
    model_name: str = "gpt-4.1-mini",
    prompt_version: str = "v1",
) -> AIClassificationResult:
    settings = get_settings()
    if openai is None:
        raise RuntimeError("OpenAI SDK is not installed.")
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured.")

    client = openai.AsyncOpenAI(api_key=settings.openai_api_key)
    response = await client.chat.completions.create(
        model=model_name,
        temperature=0,
        max_tokens=300,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": CLASSIFIER_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Classify this ticket.\n"
                    f"Title: {title}\n"
                    f"Description: {description}\n"
                    f"Requested service: {requested_service}\n"
                    f"Requester department: {requester_department}\n"
                ),
            }
        ],
    )
    raw_text = _extract_text(response)

    try:
        payload = _extract_json_object(raw_text)
        return AIClassificationResult(
            category=payload.get("category"),
            subcategory=payload.get("subcategory"),
            priority=payload.get("priority", "P3"),
            confidence=float(payload.get("confidence", 0.0)),
            reasoning=str(payload.get("reasoning", "")),
            model_name=model_name,
            prompt_version=prompt_version,
        )
    except (json.JSONDecodeError, TypeError, ValueError, ValidationError):
        return AIClassificationResult(
            category=None,
            subcategory=None,
            priority="P3",
            confidence=0.0,
            reasoning="Unable to parse model output.",
            model_name=model_name,
            prompt_version=prompt_version,
        )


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
