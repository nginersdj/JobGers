"""Typed configuration for SVC-007 outreach-service (Tech PRD §7.4 & §8.2)."""

from __future__ import annotations

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class OutreachSettings(BaseSettings):
    """Environment-backed settings for outreach-service (`OUTREACH_*`)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    outreach_host: str = Field(default="127.0.0.1", validation_alias="OUTREACH_HOST")
    outreach_port: int = Field(
        default=8007,
        ge=1,
        le=65535,
        validation_alias=AliasChoices("OUTREACH_PORT", "OUTREACH_SERVICE_PORT"),
    )
    outreach_db_path: str = Field(
        default="data/outreach/service.db", validation_alias="OUTREACH_DB_PATH"
    )
    feature_outreach_enabled: bool = Field(
        default=False, validation_alias="FEATURE_OUTREACH_ENABLED"
    )
    outreach_contact_provider: str = Field(
        default="fake", validation_alias="OUTREACH_CONTACT_PROVIDER"
    )
    outreach_contact_api_key: str | None = Field(
        default=None, validation_alias="OUTREACH_CONTACT_API_KEY"
    )
    outreach_contact_search_url: str = Field(
        default="", validation_alias="OUTREACH_CONTACT_SEARCH_URL"
    )
    outreach_contact_timeout_seconds: float = Field(
        default=10.0, gt=0, validation_alias="OUTREACH_CONTACT_TIMEOUT_SECONDS"
    )
    ai_provider: str = Field(default="fake", validation_alias="AI_PROVIDER")
    ai_model: str = Field(default="", validation_alias="AI_MODEL")
    ai_api_key: str | None = Field(default=None, validation_alias="AI_API_KEY")
    ollama_base_url: str = Field(
        default="http://127.0.0.1:11434", validation_alias="OLLAMA_BASE_URL"
    )
    llm_timeout_seconds: float = Field(default=90.0, gt=0, validation_alias="LLM_TIMEOUT_SECONDS")
    profile_service_url: str = Field(
        default="http://127.0.0.1:8001", validation_alias="PROFILE_SERVICE_URL"
    )
    tracker_service_url: str = Field(
        default="http://127.0.0.1:8004", validation_alias="TRACKER_SERVICE_URL"
    )
    prompts_dir: str | None = Field(default=None, validation_alias="PROMPTS_DIR")
    jobgers_session_secret: str = Field(
        default="dev-local-session", validation_alias="JOBGERS_SESSION_SECRET"
    )
    cors_allowed_origins: str = Field(
        default="http://127.0.0.1:3000",
        validation_alias=AliasChoices("CORS_ALLOWED_ORIGINS", "CORS_ORIGINS"),
    )
    log_level: str = Field(
        default="INFO", validation_alias=AliasChoices("LOG_LEVEL", "JOBGERS_LOG_LEVEL")
    )

    def parsed_cors_origins(self) -> tuple[str, ...]:
        """Parse comma-separated CORS allowed origins."""
        return tuple(o.strip() for o in self.cors_allowed_origins.split(",") if o.strip())
