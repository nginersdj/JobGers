"""DB-007 repository protocol for SVC-007 outreach-service."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from services.outreach.domain.entities import OutreachDraft


class OutreachRepository(Protocol):
    """Persistence contract for DB-007 (`outreach_drafts`, `processed_events`)."""

    async def ping(self) -> bool: ...

    async def create_draft(
        self,
        draft: OutreachDraft,
        *,
        idempotency_key: str | None = None,
    ) -> OutreachDraft: ...

    async def get_draft(self, draft_id: str) -> OutreachDraft | None: ...

    async def get_idempotent_draft(self, idempotency_key: str) -> OutreachDraft | None: ...

    async def update_draft(self, draft: OutreachDraft) -> OutreachDraft: ...

    async def delete_draft(self, draft_id: str) -> bool: ...

    async def has_processed_event(self, event_id: str) -> bool: ...

    async def mark_event_processed(
        self,
        event_id: str,
        event_type: str,
        processed_at: datetime,
    ) -> None: ...

    async def clear_all(self) -> None: ...
