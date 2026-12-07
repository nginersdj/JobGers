"""External client ports for SVC-004 Tracker API-009 and optional PORT-001 LLM classifier."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from services.email_sync.domain.classifier import LlmClassificationHint
from services.email_sync.domain.entities import TrackedApplicationCandidate


class TrackerClient(Protocol):
    """Read-only HTTP client contract for fetching active tracked applications (`API-009`)."""

    async def list_active_applications(
        self,
        *,
        correlation_id: str | None = None,
    ) -> list[TrackedApplicationCandidate]: ...


class EmailLlmClassifier(Protocol):
    """Optional `PORT-001` email status classification port (receives <=400-char snippet only)."""

    async def classify_email(
        self,
        *,
        sender: str,
        subject: str,
        snippet: str,
        candidates: Sequence[TrackedApplicationCandidate],
    ) -> LlmClassificationHint | None: ...
