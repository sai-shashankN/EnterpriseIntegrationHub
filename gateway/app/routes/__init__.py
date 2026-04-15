from app.routes.events import router as events_router
from app.routes.health import router as health_router
from app.routes.operator import router as operator_router
from app.routes.tickets import router as tickets_router
from app.routes.workflows import router as workflows_router

__all__ = ["events_router", "health_router", "operator_router", "tickets_router", "workflows_router"]
