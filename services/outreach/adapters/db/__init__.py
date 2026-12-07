"""SQLite WAL database adapters for DB-007."""

from __future__ import annotations

from services.outreach.adapters.db.models import (
    Base,
    OutreachDraftRow,
    OutreachIdempotencyRow,
    ProcessedEventRow,
)
from services.outreach.adapters.db.repository import (
    SqlAlchemyOutreachRepository,
    create_sqlite_engine,
)

__all__ = [
    "Base",
    "OutreachDraftRow",
    "OutreachIdempotencyRow",
    "ProcessedEventRow",
    "SqlAlchemyOutreachRepository",
    "create_sqlite_engine",
]
