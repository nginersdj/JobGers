"""FastAPI interface layer for SVC-007 outreach-service."""

from __future__ import annotations

from services.outreach.api.main import app, create_app
from services.outreach.api.routes import SERVICE_NAME, router

__all__ = ["SERVICE_NAME", "app", "create_app", "router"]
