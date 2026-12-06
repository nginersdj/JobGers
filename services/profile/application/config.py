"""Typed configuration for SVC-001 profile-service (Tech PRD §7.4 & §8.2)."""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ProfileSettings(BaseSettings):
    """Environment-backed settings for profile-service (`PROFILE_*`)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    profile_host: str = Field(default="127.0.0.1", validation_alias="PROFILE_HOST")
    profile_port: int = Field(default=8001, validation_alias="PROFILE_PORT")
    profile_db_path: str = Field(
        default="./data/profile/service.db",
        validation_alias="PROFILE_DB_PATH",
    )
    profile_blob_dir: str = Field(
        default="./data/blobs/profile",
        validation_alias="PROFILE_BLOB_DIR",
    )
    profile_max_upload_mb: int = Field(
        default=10,
        ge=1,
        validation_alias="PROFILE_MAX_UPLOAD_MB",
    )
    peer_clear_urls: str = Field(default="", validation_alias="PEER_CLEAR_URLS")
    clear_fanout_timeout_seconds: float = Field(
        default=4.0,
        gt=0.0,
        validation_alias="CLEAR_FANOUT_TIMEOUT_SECONDS",
    )
    jobgers_session_secret: str = Field(
        default="dev-local-session",
        validation_alias="JOBGERS_SESSION_SECRET",
    )
    jobgers_log_level: str = Field(default="INFO", validation_alias="JOBGERS_LOG_LEVEL")
    cors_allowed_origins: str = Field(
        default="http://127.0.0.1:3000",
        validation_alias="CORS_ALLOWED_ORIGINS",
    )

    @property
    def max_upload_bytes(self) -> int:
        """Maximum resume file upload size in bytes."""
        return self.profile_max_upload_mb * 1024 * 1024

    def parsed_cors_origins(self) -> tuple[str, ...]:
        """Parse comma-separated CORS allowed origins."""
        return tuple(
            origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()
        )

    def parsed_peer_targets(self) -> list[tuple[str, str]]:
        """Parse `PEER_CLEAR_URLS` entries (`service=url` or plain `url`)."""
        targets: list[tuple[str, str]] = []
        for idx, raw_item in enumerate(self.peer_clear_urls.split(","), start=1):
            item = raw_item.strip()
            if not item:
                continue
            if "=" in item:
                name, url = item.split("=", 1)
                targets.append((name.strip() or f"peer-{idx}", url.strip()))
            else:
                targets.append((_infer_service_name(item, idx), item))
        return targets


def _infer_service_name(url: str, fallback_idx: int) -> str:
    lowered = url.lower()
    for port, svc_name in (
        (":8002", "discovery-service"),
        (":8003", "pack-service"),
        (":8004", "tracker-service"),
        (":8005", "email-sync-service"),
        (":8006", "notification-service"),
        (":8007", "outreach-service"),
        ("discovery", "discovery-service"),
        ("pack", "pack-service"),
        ("tracker", "tracker-service"),
        ("email", "email-sync-service"),
        ("notification", "notification-service"),
        ("outreach", "outreach-service"),
    ):
        if port in lowered:
            return svc_name
    return f"peer-{fallback_idx}"
