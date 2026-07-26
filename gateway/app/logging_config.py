from __future__ import annotations

import json
import logging
from contextvars import ContextVar
from datetime import datetime, timezone


correlation_id_context: ContextVar[str] = ContextVar("correlation_id", default="-")


def set_correlation_id(correlation_id: str) -> None:
    correlation_id_context.set(correlation_id)


def get_correlation_id() -> str:
    return correlation_id_context.get()


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname.lower(),
            "message": record.getMessage(),
            "logger": record.name,
            "correlation_id": get_correlation_id(),
            "module": getattr(record, "hub_module", record.module),
            "action": getattr(record, "action", "-"),
        }
        for field_name in (
            "ticket_id",
            "source_system",
            "status",
            "duration_ms",
            "attempt",
            "error_code",
            "ai_model",
            "prompt_version",
            "trace_id",
            "agent_run_id",
            "node_name",
            "risk_level",
            "approval_required",
            "estimated_cost_usd",
        ):
            if hasattr(record, field_name):
                payload[field_name] = getattr(record, field_name)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    root_logger = logging.getLogger()
    root_logger.handlers.clear()

    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))
