"""Typed configuration for SVC-006 notification-service (Tech PRD §7.4 & §8.2)."""

from __future__ import annotations

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class NotificationSettings(BaseSettings):
    """Environment-backed settings for notification-service (`NOTIFICATION_*`)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    notification_host: str = Field(
        default="127.0.0.1",
        validation_alias="NOTIFICATION_HOST",
    )
    notification_port: int = Field(
        default=8006,
        ge=1,
        le=65535,
        validation_alias=AliasChoices("NOTIFICATION_PORT", "NOTIFICATION_SERVICE_PORT"),
    )
    notification_db_path: str = Field(
        default="data/notification/service.db",
        validation_alias="NOTIFICATION_DB_PATH",
    )
    notification_retention_days: int = Field(
        default=90,
        ge=1,
        validation_alias="NOTIFICATION_RETENTION_DAYS",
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

    def parsed_cors_origins(self) -> tuple[str, ...]:
        """Parse comma-separated CORS allowed origins."""
        return tuple(
            origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()
        )
