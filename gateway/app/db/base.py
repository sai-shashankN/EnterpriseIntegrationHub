from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


from app.models.ai_decision import AIDecision  # noqa: E402,F401
from app.models.agent_run import AgentRun, AgentSpan  # noqa: E402,F401
from app.models.event import TicketEvent  # noqa: E402,F401
from app.models.external_link import ExternalTicketLink  # noqa: E402,F401
from app.models.health_check import SystemHealthCheck  # noqa: E402,F401
from app.models.knowledge import KnowledgeArticle  # noqa: E402,F401
from app.models.module_execution import ModuleExecution  # noqa: E402,F401
from app.models.sla import SLADeadline  # noqa: E402,F401
from app.models.ticket import Ticket  # noqa: E402,F401
from app.models.workflow import WorkflowRun  # noqa: E402,F401
