"""Typed configuration for SVC-002 discovery-service (Tech PRD §7.4 & §8.2)."""

from __future__ import annotations

from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class DiscoverySettings(BaseSettings):
    """Environment-backed settings for discovery-service (`DISCOVERY_*`)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    discovery_host: str = Field(
        default="127.0.0.1",
        validation_alias="DISCOVERY_HOST",
    )
    discovery_port: int = Field(
        default=8002,
        ge=1,
        le=65535,
        validation_alias=AliasChoices("DISCOVERY_PORT", "DISCOVERY_SERVICE_PORT"),
    )
    discovery_db_path: str = Field(
        default="data/discovery/service.db",
        validation_alias="DISCOVERY_DB_PATH",
    )
    discovery_daily_target_max: int = Field(
        default=30,
        ge=1,
        le=100,
        validation_alias="DISCOVERY_DAILY_TARGET_MAX",
    )
    discovery_dedup_days: int = Field(
        default=60,
        ge=1,
        validation_alias="DISCOVERY_DEDUP_DAYS",
    )
    discovery_archive_days: int = Field(
        default=14,
        ge=1,
        validation_alias="DISCOVERY_ARCHIVE_DAYS",
    )
    discovery_fetch_concurrency: int = Field(
        default=5,
        ge=1,
        le=20,
        validation_alias="DISCOVERY_FETCH_CONCURRENCY",
    )
    discovery_source_timeout_seconds: float = Field(
        default=30.0,
        gt=0.0,
        validation_alias="DISCOVERY_SOURCE_TIMEOUT_SECONDS",
    )
    discovery_source_max_retries: int = Field(
        default=3,
        ge=0,
        le=5,
        validation_alias="DISCOVERY_SOURCE_MAX_RETRIES",
    )
    discovery_source_mode: Literal["fake", "live"] = Field(
        default="fake",
        validation_alias="DISCOVERY_SOURCE_MODE",
    )
    profile_service_url: str = Field(
        default="http://127.0.0.1:8001",
        validation_alias="PROFILE_SERVICE_URL",
    )
    notification_service_url: str = Field(
        default="http://127.0.0.1:8006",
        validation_alias="NOTIFICATION_SERVICE_URL",
    )
    pack_service_url: str = Field(
        default="http://127.0.0.1:8003",
        validation_alias="PACK_SERVICE_URL",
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

    def outbox_routes(self) -> dict[str, list[str]]:
        """Build local HTTP outbox delivery routes for EVT-001, EVT-002, and EVT-006."""
        notif_endpoint = f"{self.notification_service_url.rstrip('/')}/internal/events"
        pack_endpoint = f"{self.pack_service_url.rstrip('/')}/internal/events"
        return {
            "discovery.fetch_completed.v1": [notif_endpoint],
            "system.integration_issue.v1": [notif_endpoint],
            "discovery.job_approved.v1": [pack_endpoint],
        }
