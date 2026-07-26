from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from app.config import Settings


@dataclass(frozen=True)
class ModelResult:
    diagnosis: str
    confidence: float
    input_tokens: int
    output_tokens: int
    backend: str


class FoundryDiagnosisClient:
    """Microsoft Foundry Responses client with a strict, non-authoritative output boundary."""

    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def configured(self) -> bool:
        return bool(self.settings.foundry_project_endpoint)

    def diagnose(
        self,
        *,
        query: str,
        affected_system: str,
        severity: str,
        policies: list[dict[str, Any]],
    ) -> ModelResult:
        if not self.configured:
            raise RuntimeError("FOUNDRY_PROJECT_ENDPOINT is not configured")
        try:
            from azure.ai.projects import AIProjectClient
            from azure.identity import DefaultAzureCredential
        except ImportError as exc:
            raise RuntimeError("Azure AI Projects dependencies are not installed") from exc

        prompt = (
            "You are an enterprise IT diagnosis assistant. The policy engine, not you, authorizes actions. "
            "Return JSON only with keys diagnosis (string) and confidence (0 to 1). Do not include secrets.\n"
            f"Severity: {severity}\nSystem: {affected_system}\nIssue: {query}\n"
            f"Retrieved policies: {json.dumps(policies, ensure_ascii=False)}"
        )
        project = AIProjectClient(
            endpoint=self.settings.foundry_project_endpoint,
            credential=DefaultAzureCredential(),
        )
        with project:
            response = project.get_openai_client().responses.create(
                model=self.settings.foundry_model_deployment_name,
                input=prompt,
            )
        payload = json.loads(response.output_text)
        diagnosis = str(payload["diagnosis"]).strip()
        confidence = max(0.0, min(float(payload["confidence"]), 1.0))
        usage = getattr(response, "usage", None)
        return ModelResult(
            diagnosis=diagnosis[:2000],
            confidence=confidence,
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
            backend="azure-ai-foundry",
        )
