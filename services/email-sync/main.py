"""Container/CLI entrypoint re-exporting FastAPI app from services.email_sync.api.main."""

from __future__ import annotations

from services.email_sync.api.main import app, create_app

__all__ = ["app", "create_app"]
