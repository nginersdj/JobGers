"""Typed configuration for SVC-004 tracker-service (Tech PRD §7.4 & §8.2)."""

from __future__ import annotations

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class TrackerSettings(BaseSettings):
    """Environment-backed settings for tracker-service (`TRACKER_*`)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    tracker_host: str = Field(
        default="127.0.0.1",
        validation_alias="TRACKER_HOST",
    )
    tracker_port: int = Field(
        default=8004,
        ge=1,
        le=65535,
        validation_alias=AliasChoices("TRACKER_PORT", "TRACKER_SERVICE_PORT"),
    )
    tracker_db_path: str = Field(
        default="data/tracker/service.db",
        validation_alias="TRACKER_DB_PATH",
    )
    tracker_silent_days: int = Field(
        default=14,
        ge=1,
        validation_alias="TRACKER_SILENT_DAYS",
    )
    feature_insights_enabled: bool = Field(
        default=False,
        validation_alias="FEATURE_INSIGHTS_ENABLED",
    )
    discovery_service_url: str = Field(
        default="http://127.0.0.1:8002",
        validation_alias="DISCOVERY_SERVICE_URL",
    )
    pack_service_url: str = Field(
        default="http://127.0.0.1:8003",
        validation_alias="PACK_SERVICE_URL",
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

    def parsed_cors_origins(self) -> tuple[str, ...]:
        """Parse comma-separated CORS allowed origins."""
        return tuple(origin.strip() for origin in self.cors_origins.split(",") if origin.strip())

    def outbox_routes(self) -> dict[str, list[str]]:
        """Build local HTTP outbox delivery routes for EVT-005."""
        notif_endpoint = f"{self.notification_service_url.rstrip('/')}/internal/events"
        return {
            "tracker.silent_followup_due.v1": [notif_endpoint],
        }
