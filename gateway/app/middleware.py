from __future__ import annotations

import logging
from time import perf_counter
from uuid import uuid4

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.logging_config import set_correlation_id


logger = logging.getLogger(__name__)


class CorrelationMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        correlation_id = request.headers.get("X-Correlation-ID") or str(uuid4())
        request.state.correlation_id = correlation_id
        set_correlation_id(correlation_id)

        started_at = perf_counter()
        try:
            response = await call_next(request)
        finally:
            duration_ms = round((perf_counter() - started_at) * 1000, 2)
            logger.info(
                "request.completed",
                extra={
                    "hub_module": "gateway",
                    "action": "http_request",
                    "duration_ms": duration_ms,
                },
            )
            set_correlation_id("-")

        response.headers["X-Correlation-ID"] = correlation_id
        return response
