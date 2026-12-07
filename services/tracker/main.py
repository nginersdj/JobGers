"""Container/CLI entrypoint re-exporting FastAPI app from services.tracker.api.main."""

from __future__ import annotations

from services.tracker.api.main import app, create_app

__all__ = ["app", "create_app"]
