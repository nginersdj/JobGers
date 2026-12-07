"""Typed configuration for SVC-005 email-sync-service (Tech PRD §7.4 & §8.2)."""

from __future__ import annotations

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from services.email_sync.domain.entities import (
    DEFAULT_CONFIDENCE_THRESHOLD,
    EVENT_EMAIL_AMBIGUOUS_FLAGGED,
    EVENT_EMAIL_STATUS_DETECTED,
    EVENT_INTEGRATION_ISSUE,
)


class EmailSyncSettings(BaseSettings):
    """Environment-backed settings for email-sync-service (`EMAIL_SYNC_*` & `EMAIL_*` aliases)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    email_sync_host: str = Field(
        default="127.0.0.1",
        validation_alias=AliasChoices("EMAIL_SYNC_HOST", "EMAIL_SERVICE_HOST"),
    )
    email_sync_port: int = Field(
        default=8005,
        ge=1,
        le=65535,
        validation_alias=AliasChoices("EMAIL_SYNC_PORT", "EMAIL_SERVICE_PORT"),
    )
    email_sync_db_path: str = Field(
        default="data/email-sync/service.db",
        validation_alias=AliasChoices("EMAIL_SYNC_DB_PATH", "EMAIL_DB_PATH"),
    )
    email_adapter: str = Field(
        default="fake",
        validation_alias="EMAIL_ADAPTER",
    )
    imap_folder: str = Field(
        default="INBOX",
        validation_alias=AliasChoices("IMAP_FOLDER", "EMAIL_IMAP_FOLDER"),
    )
    email_imap_host: str = Field(
        default="",
        validation_alias=AliasChoices("EMAIL_IMAP_HOST", "IMAP_HOST"),
    )
    email_imap_port: int = Field(
        default=993,
        ge=1,
        le=65535,
        validation_alias=AliasChoices("EMAIL_IMAP_PORT", "IMAP_PORT"),
    )
    email_imap_username: str = Field(
        default="",
        validation_alias=AliasChoices("EMAIL_IMAP_USERNAME", "IMAP_USERNAME"),
    )
    email_lookback_days: int = Field(
        default=30,
        ge=1,
        le=365,
        validation_alias="EMAIL_LOOKBACK_DAYS",
    )
    email_confidence_threshold: float = Field(
        default=DEFAULT_CONFIDENCE_THRESHOLD,
        ge=0.0,
        le=1.0,
        validation_alias="EMAIL_CONFIDENCE_THRESHOLD",
    )
    tracker_service_url: str = Field(
        default="http://127.0.0.1:8004",
        validation_alias="TRACKER_SERVICE_URL",
    )
    notification_service_url: str = Field(
        default="http://127.0.0.1:8006",
        validation_alias="NOTIFICATION_SERVICE_URL",
    )
    jobgers_session_secret: str = Field(
        default="dev-local-session",
        validation_alias="JOBGERS_SESSION_SECRET",
    )
    cors_origins: str = Field(
        default="http://127.0.0.1:3000",
        validation_alias=AliasChoices("CORS_ORIGINS", "CORS_ALLOWED_ORIGINS"),
    )
    log_level: str = Field(
        default="INFO",
        validation_alias=AliasChoices("LOG_LEVEL", "JOBGERS_LOG_LEVEL"),
    )
    env_file_path: str = Field(
        default=".env",
        validation_alias="JOBGERS_ENV_FILE",
    )

    def parsed_cors_origins(self) -> tuple[str, ...]:
        """Parse comma-separated CORS allowed origins."""
        return tuple(origin.strip() for origin in self.cors_origins.split(",") if origin.strip())

    def outbox_routes(self) -> dict[str, list[str]]:
        """Build local HTTP outbox delivery routes for EVT-003, EVT-004, and EVT-006."""
        tracker_endpoint = f"{self.tracker_service_url.rstrip('/')}/internal/events"
        notif_endpoint = f"{self.notification_service_url.rstrip('/')}/internal/events"
        return {
            EVENT_EMAIL_STATUS_DETECTED: [tracker_endpoint, notif_endpoint],
            EVENT_EMAIL_AMBIGUOUS_FLAGGED: [notif_endpoint],
            EVENT_INTEGRATION_ISSUE: [notif_endpoint],
        }
