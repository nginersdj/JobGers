"""Pure domain entities and constants for SVC-007 outreach-service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

EVENT_DATA_CLEAR_REQUESTED = "workspace.data_clear_requested.v1"
MAX_CONTACTS = 5
MIN_DRAFT_MESSAGE_LEN = 10
MAX_DRAFT_MESSAGE_LEN = 2000


def normalize_utc(dt: datetime) -> datetime:
    """Return a timezone-aware UTC datetime."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class HiringManagerContact:
    """Publicly listed hiring manager contact metadata (FR-010, SEC-006)."""

    name: str
    title: str
    profile_url: str


@dataclass(frozen=True, slots=True)
class OutreachDraft:
    """Editable manual-send-only cold outreach draft (DB-007, BR-007)."""

    id: str
    tracked_application_id: str
    contacts: tuple[HiringManagerContact, ...]
    draft_message: str
    sent_manually_at: datetime | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class MasterBulletSnapshot:
    """Read-only snapshot of an SVC-001 ResumeBullet used for BR-001 verification."""

    id: str
    org_or_title: str
    content_text: str
    skills_tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TrackedApplicationSnapshot:
    """Read-only snapshot of an SVC-004 TrackedApplication."""

    id: str
    company: str
    role_title: str
    notes: str | None = None
