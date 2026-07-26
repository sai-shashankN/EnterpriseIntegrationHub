from __future__ import annotations

import logging
import os
import time
from datetime import UTC, datetime
from functools import wraps
from typing import Any, Callable

from opentelemetry import trace


logger = logging.getLogger("enterprise_hub.agentops")
tracer = trace.get_tracer("enterprise-integration-hub.agentops")


def configure_agentops_telemetry() -> None:
    application_insights = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING", "").strip()
    if application_insights:
        try:
            from azure.monitor.opentelemetry import configure_azure_monitor

            configure_azure_monitor(
                connection_string=application_insights,
                logger_name="enterprise_hub",
                enable_trace_based_sampling_for_logs=True,
            )
            return
        except Exception:
            logger.exception(
                "agentops.azure_monitor.configuration_failed",
                extra={"hub_module": "agentops", "action": "configure_azure_monitor"},
            )
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    if not endpoint:
        return
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider = TracerProvider(resource=Resource.create({"service.name": "enterprise-hub-agentops"}))
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        trace.set_tracer_provider(provider)
    except Exception:
        logger.exception(
            "agentops.telemetry.configuration_failed",
            extra={"hub_module": "agentops", "action": "configure_telemetry"},
        )


def observed_node(node_name: str) -> Callable[[Callable[[dict[str, Any]], dict[str, Any]]], Callable]:
    def decorate(function: Callable[[dict[str, Any]], dict[str, Any]]) -> Callable:
        @wraps(function)
        def wrapped(*args: Any) -> dict[str, Any]:
            state = args[-1]
            started_at = datetime.now(UTC)
            started = time.perf_counter()
            status = "ok"
            safe_input = {
                "category": state.get("category"),
                "severity": state.get("severity"),
                "affected_system": state.get("affected_system"),
                "approval_granted": state.get("approval_granted", False),
            }
            try:
                with tracer.start_as_current_span(node_name) as span:
                    span.set_attribute("agent.trace_id", state["trace_id"])
                    span.set_attribute("agent.node", node_name)
                    result = function(*args)
            except Exception as exc:
                status = "error"
                result = {
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            finished_at = datetime.now(UTC)
            duration_ms = max(0, round((time.perf_counter() - started) * 1000))
            safe_output = {
                key: value
                for key, value in result.items()
                if key not in {"query", "employee_id", "spans", "state_json"}
            }
            span_record = {
                "trace_id": state["trace_id"],
                "node_name": node_name,
                "status": status,
                "duration_ms": duration_ms,
                "input_json": safe_input,
                "output_json": safe_output,
                "attributes_json": {
                    "model_backend": result.get("model_backend", state.get("model_backend", "deterministic")),
                    "policy_count": len(result.get("policy_hits", state.get("policy_hits", []))),
                    "prompt_version": "it-support-v1",
                },
                "started_at": started_at.isoformat(),
                "finished_at": finished_at.isoformat(),
            }
            logger.info(
                "agentops.node.completed",
                extra={
                    "hub_module": "agentops",
                    "action": "node_completed",
                    "trace_id": state["trace_id"],
                    "node_name": node_name,
                    "status": status,
                    "duration_ms": duration_ms,
                    "risk_level": result.get("risk_level"),
                    "approval_required": result.get("approval_required"),
                },
            )
            result["spans"] = [*state.get("spans", []), span_record]
            return result

        return wrapped

    return decorate
