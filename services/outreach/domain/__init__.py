"""Pure domain layer for SVC-007 outreach-service."""

from __future__ import annotations

from services.outreach.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    MAX_CONTACTS,
    MAX_DRAFT_MESSAGE_LEN,
    MIN_DRAFT_MESSAGE_LEN,
    HiringManagerContact,
    MasterBulletSnapshot,
    OutreachDraft,
    TrackedApplicationSnapshot,
    normalize_utc,
)
from services.outreach.domain.rules import (
    build_fallback_outreach_template,
    cap_public_contacts,
    validate_draft_message,
    verify_outreach_truthfulness,
)

__all__ = [
    "EVENT_DATA_CLEAR_REQUESTED",
    "MAX_CONTACTS",
    "MAX_DRAFT_MESSAGE_LEN",
    "MIN_DRAFT_MESSAGE_LEN",
    "HiringManagerContact",
    "MasterBulletSnapshot",
    "OutreachDraft",
    "TrackedApplicationSnapshot",
    "build_fallback_outreach_template",
    "cap_public_contacts",
    "normalize_utc",
    "validate_draft_message",
    "verify_outreach_truthfulness",
]
