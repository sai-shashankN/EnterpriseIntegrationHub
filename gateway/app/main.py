from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import get_settings
from app.agentops.observability import configure_agentops_telemetry
from app.logging_config import configure_logging
from app.middleware import CorrelationMiddleware
from app.routes.events import router as events_router
from app.routes.health import router as health_router
from app.routes.operator import router as operator_router
from app.routes.servicenow import router as servicenow_router
from app.routes.tickets import router as tickets_router
from app.routes.workflows import router as workflows_router
from app.routes.agentops import router as agentops_router

configure_agentops_telemetry()
configure_logging(get_settings().log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI):
    settings = get_settings()
    application.state.runtime_config = settings.load_runtime_config()
    logger.info(
        "application.startup",
        extra={"hub_module": "gateway", "action": "startup"},
    )
    yield
    logger.info(
        "application.shutdown",
        extra={"hub_module": "gateway", "action": "shutdown"},
    )


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title="Enterprise Integration Hub Gateway",
        version=settings.app_version,
        lifespan=lifespan,
    )
    application.add_middleware(CorrelationMiddleware)
    application.include_router(health_router)
    application.include_router(tickets_router)
    application.include_router(events_router)
    application.include_router(operator_router)
    application.include_router(servicenow_router)
    application.include_router(workflows_router)
    application.include_router(agentops_router)
    return application


app = create_app()
