"""Container/CLI entrypoint re-exporting FastAPI app from services.notification.api.main."""

from __future__ import annotations

from services.notification.api.main import app, create_app

__all__ = ["app", "create_app"]
