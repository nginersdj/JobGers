"""Typed configuration for SVC-003 pack-service (Tech PRD §7.4, §8.2, §12.2)."""

from __future__ import annotations

import os
from typing import Any

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _empty_str_to_none(value: Any) -> Any:
    if isinstance(value, str) and not value.strip():
        return None
    return value


class PackSettings(BaseSettings):
    """Environment-backed settings for pack-service (`PACK_*`, `AI_*`)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    pack_host: str = Field(
        default="127.0.0.1",
        validation_alias="PACK_HOST",
    )
    pack_port: int = Field(
        default=8003,
        ge=1,
        le=65535,
        validation_alias=AliasChoices("PACK_PORT", "PACK_SERVICE_PORT"),
    )
    pack_db_path: str = Field(
        default="data/pack/service.db",
        validation_alias="PACK_DB_PATH",
    )
    pack_blob_dir: str = Field(
        default="data/blobs/pack",
        validation_alias="PACK_BLOB_DIR",
    )
    tectonic_bin_path: str = Field(
        default="tectonic",
        validation_alias="TECTONIC_BIN_PATH",
    )

    ai_provider: str = Field(
        default="fake",
        validation_alias="AI_PROVIDER",
    )
    ai_model: str = Field(
        default="",
        validation_alias="AI_MODEL",
    )
    ai_fallback_provider: str | None = Field(
        default=None,
        validation_alias="AI_FALLBACK_PROVIDER",
    )
    ai_fallback_model: str | None = Field(
        default=None,
        validation_alias="AI_FALLBACK_MODEL",
    )
    ai_api_key: str | None = Field(
        default=None,
        validation_alias="AI_API_KEY",
    )
    ai_monthly_budget_usd: float = Field(
        default=10.0,
        ge=0.0,
        validation_alias="AI_MONTHLY_BUDGET_USD",
    )
    llm_timeout_seconds: float = Field(
        default=90.0,
        gt=0.0,
        validation_alias="LLM_TIMEOUT_SECONDS",
    )
    llm_max_retries: int = Field(
        default=3,
        ge=0,
        le=5,
        validation_alias="LLM_MAX_RETRIES",
    )
    ollama_base_url: str = Field(
        default="http://127.0.0.1:11434",
        validation_alias="OLLAMA_BASE_URL",
    )

    ai_task_tailor_resume_provider: str | None = Field(
        default=None,
        validation_alias="AI_TASK_TAILOR_RESUME_PROVIDER",
    )
    ai_task_tailor_resume_model: str | None = Field(
        default=None,
        validation_alias="AI_TASK_TAILOR_RESUME_MODEL",
    )
    ai_task_draft_cover_letter_provider: str | None = Field(
        default=None,
        validation_alias="AI_TASK_DRAFT_COVER_LETTER_PROVIDER",
    )
    ai_task_draft_cover_letter_model: str | None = Field(
        default=None,
        validation_alias="AI_TASK_DRAFT_COVER_LETTER_MODEL",
    )
    ai_task_extract_skills_provider: str | None = Field(
        default=None,
        validation_alias="AI_TASK_EXTRACT_SKILLS_PROVIDER",
    )
    ai_task_extract_skills_model: str | None = Field(
        default=None,
        validation_alias="AI_TASK_EXTRACT_SKILLS_MODEL",
    )
    ai_task_classify_email_provider: str | None = Field(
        default=None,
        validation_alias="AI_TASK_CLASSIFY_EMAIL_PROVIDER",
    )
    ai_task_classify_email_model: str | None = Field(
        default=None,
        validation_alias="AI_TASK_CLASSIFY_EMAIL_MODEL",
    )
    ai_task_draft_outreach_provider: str | None = Field(
        default=None,
        validation_alias="AI_TASK_DRAFT_OUTREACH_PROVIDER",
    )
    ai_task_draft_outreach_model: str | None = Field(
        default=None,
        validation_alias="AI_TASK_DRAFT_OUTREACH_MODEL",
    )

    profile_service_url: str = Field(
        default="http://127.0.0.1:8001",
        validation_alias="PROFILE_SERVICE_URL",
    )
    discovery_service_url: str = Field(
        default="http://127.0.0.1:8002",
        validation_alias="DISCOVERY_SERVICE_URL",
    )
    prompts_dir: str | None = Field(
        default=None,
        validation_alias="PROMPTS_DIR",
    )
    jobgers_session_secret: str = Field(
        default="dev-local-session",
        validation_alias="JOBGERS_SESSION_SECRET",
    )
    log_level: str = Field(
        default="INFO",
        validation_alias=AliasChoices("LOG_LEVEL", "JOBGERS_LOG_LEVEL"),
    )
    cors_allowed_origins: str = Field(
        default="http://127.0.0.1:3000",
        validation_alias="CORS_ALLOWED_ORIGINS",
    )

    @field_validator(
        "ai_fallback_provider",
        "ai_fallback_model",
        "ai_api_key",
        "prompts_dir",
        "ai_task_tailor_resume_provider",
        "ai_task_tailor_resume_model",
        "ai_task_draft_cover_letter_provider",
        "ai_task_draft_cover_letter_model",
        "ai_task_extract_skills_provider",
        "ai_task_extract_skills_model",
        "ai_task_classify_email_provider",
        "ai_task_classify_email_model",
        "ai_task_draft_outreach_provider",
        "ai_task_draft_outreach_model",
        mode="before",
    )
    @classmethod
    def _normalize_optional_strings(cls, value: Any) -> Any:
        return _empty_str_to_none(value)

    def parsed_cors_origins(self) -> tuple[str, ...]:
        """Parse comma-separated CORS allowed origins."""
        return tuple(
            origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()
        )

    def resolve_task_provider_and_model(self, task: str | None = None) -> tuple[str, str]:
        """Resolve `(provider, model)` applying optional `AI_TASK_<TASK>_*` overrides."""
        provider = self.ai_provider.strip().lower()
        model = self.ai_model.strip()

        if task:
            slug = task.strip().lower()
            task_provider = getattr(self, f"ai_task_{slug}_provider", None) or os.environ.get(
                f"AI_TASK_{slug.upper()}_PROVIDER"
            )
            task_model = getattr(self, f"ai_task_{slug}_model", None) or os.environ.get(
                f"AI_TASK_{slug.upper()}_MODEL"
            )
            if isinstance(task_provider, str) and task_provider.strip():
                provider = task_provider.strip().lower()
            if isinstance(task_model, str) and task_model.strip():
                model = task_model.strip()

        return provider, model
