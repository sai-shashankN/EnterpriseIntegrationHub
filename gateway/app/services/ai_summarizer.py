from __future__ import annotations

from app.config import get_settings

try:
    import openai
except ImportError:  # pragma: no cover - dependency is declared but may be absent in local tooling.
    openai = None


SUMMARY_SYSTEM_PROMPT = "Summarize this IT ticket resolution in 2-3 sentences for handoff notes."


async def generate_resolution_summary(
    *,
    title: str,
    description: str,
    events: list[dict],
    model_name: str = "gpt-4.1-mini",
) -> str:
    settings = get_settings()
    if openai is None:
        raise RuntimeError("OpenAI SDK is not installed.")
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured.")

    client = openai.AsyncOpenAI(api_key=settings.openai_api_key)
    response = await client.chat.completions.create(
        model=model_name,
        temperature=0,
        max_tokens=250,
        messages=[
            {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Ticket title: {title}\n"
                    f"Ticket description: {description}\n"
                    f"Key events: {events}\n"
                ),
            }
        ],
    )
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
                return content.strip()
    return str(response).strip()
