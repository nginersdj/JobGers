"""Container/CLI entrypoint re-exporting FastAPI app from services.pack.api.main."""

from __future__ import annotations

from services.pack.api.main import app, create_app

__all__ = ["app", "create_app"]
