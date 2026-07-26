from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"


class RoutingRule(BaseModel):
    category: str
    department: str | None = None
    route_to_team: str
    route_to_module: str


class RoutingDefault(BaseModel):
    route_to_team: str
    route_to_module: str
    use_ai_routing: bool = True


class RoutingRulesConfig(BaseModel):
    version: str
    rules: list[RoutingRule]
    default: RoutingDefault


class SLAPolicy(BaseModel):
    response_minutes: int
    resolution_minutes: int
    escalation_target: str


class SLAConfig(BaseModel):
    version: str
    policies: dict[str, SLAPolicy]


class RuntimeConfig(BaseModel):
    routing_rules: RoutingRulesConfig
    sla_config: SLAConfig


class Settings(BaseSettings):
    database_url: str = Field(alias="DATABASE_URL")
    api_key: str = Field(alias="API_KEY")
    n8n_webhook_url: str = Field(
        default="http://localhost:5678/webhook/ticket-processing",
        alias="N8N_WEBHOOK_URL",
    )
    postgres_user: str | None = Field(default=None, alias="POSTGRES_USER")
    postgres_password: str | None = Field(default=None, alias="POSTGRES_PASSWORD")
    postgres_db: str | None = Field(default=None, alias="POSTGRES_DB")
    n8n_basic_auth_user: str | None = Field(default=None, alias="N8N_BASIC_AUTH_USER")
    n8n_basic_auth_password: str | None = Field(
        default=None,
        alias="N8N_BASIC_AUTH_PASSWORD",
    )
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    ai_confidence_threshold: float = Field(default=0.7, alias="AI_CONFIDENCE_THRESHOLD")
    ai_model_name: str = Field(default="gpt-4.1-mini", alias="AI_MODEL_NAME")
    foundry_project_endpoint: str | None = Field(default=None, alias="FOUNDRY_PROJECT_ENDPOINT")
    foundry_model_deployment_name: str = Field(
        default="gpt-4.1-mini",
        alias="FOUNDRY_MODEL_DEPLOYMENT_NAME",
    )
    agentops_backend: str = Field(default="deterministic", alias="AGENTOPS_BACKEND")
    agentops_estimated_input_cost_per_million: float = Field(
        default=0.40,
        alias="AGENTOPS_INPUT_COST_PER_MILLION",
    )
    agentops_estimated_output_cost_per_million: float = Field(
        default=1.60,
        alias="AGENTOPS_OUTPUT_COST_PER_MILLION",
    )
    servicenow_instance_url: str | None = Field(default=None, alias="SERVICENOW_INSTANCE_URL")
    servicenow_username: str | None = Field(default=None, alias="SERVICENOW_USERNAME")
    servicenow_password: str | None = Field(default=None, alias="SERVICENOW_PASSWORD")
    servicenow_sync_enabled: bool = Field(default=False, alias="SERVICENOW_SYNC_ENABLED")
    slack_webhook_url: str | None = Field(default=None, alias="SLACK_WEBHOOK_URL")
    discord_webhook_url: str | None = Field(default=None, alias="DISCORD_WEBHOOK_URL")
    notification_channel: str = Field(default="log", alias="NOTIFICATION_CHANNEL")
    service_name: str = "gateway"
    app_version: str = "0.2.0"
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def load_runtime_config(self) -> RuntimeConfig:
        routing_config = self._load_yaml(CONFIG_DIR / "routing_rules.yaml", RoutingRulesConfig)
        sla_config = self._load_yaml(CONFIG_DIR / "sla_config.yaml", SLAConfig)
        return RuntimeConfig(routing_rules=routing_config, sla_config=sla_config)

    @staticmethod
    def _load_yaml(path: Path, model_type: type[BaseModel]) -> BaseModel:
        with path.open("r", encoding="utf-8") as file_handle:
            payload = yaml.safe_load(file_handle) or {}
        return model_type.model_validate(payload)


@lru_cache
def get_settings() -> Settings:
    return Settings()
