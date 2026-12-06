"""Pure domain entities and value objects for SVC-001 (profile-service)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

ExperienceLevel = Literal["Entry", "Mid", "Senior", "Lead"]
SectionType = Literal["experience", "project", "education", "skill", "cert"]

VALID_EXPERIENCE_LEVELS: frozenset[str] = frozenset({"Entry", "Mid", "Senior", "Lead"})
VALID_SECTION_TYPES: frozenset[str] = frozenset(
    {"experience", "project", "education", "skill", "cert"}
)


@dataclass(frozen=True)
class PreferredLocations:
    """India city and remote-India job search location preferences (FR-001, NFR-005)."""

    cities: tuple[str, ...]
    remote_india: bool = True


@dataclass(frozen=True)
class ResumeBullet:
    """Canonical atomic resume claim with stable UUIDv7 ID (BR-001)."""

    id: str
    profile_id: str
    section_type: SectionType
    org_or_title: str
    date_range: str | None
    content_text: str
    skills_tags: tuple[str, ...]
    sort_order: int


@dataclass(frozen=True)
class MasterProfile:
    """Singleton personal master profile and search preferences (DB-001)."""

    id: str
    full_name: str
    email: str
    phone: str | None
    target_titles: tuple[str, ...]
    preferred_locations: PreferredLocations
    experience_level: ExperienceLevel
    min_salary_inr: int | None
    exclusions: tuple[str, ...]
    source_blob_path: str | None
    updated_at: datetime


@dataclass(frozen=True)
class ProfileUpdateInput:
    """Validated input command for creating or updating MasterProfile preferences (UC-001)."""

    full_name: str
    email: str
    phone: str | None
    target_titles: tuple[str, ...]
    preferred_locations: PreferredLocations
    experience_level: ExperienceLevel
    min_salary_inr: int | None
    exclusions: tuple[str, ...] = ()


@dataclass(frozen=True)
class BulletEditInput:
    """Input item for editing or reordering MasterProfile resume bullets (UC-002)."""

    id: str | None
    section_type: SectionType
    org_or_title: str
    date_range: str | None
    content_text: str
    skills_tags: tuple[str, ...] = ()
    sort_order: int = 0


@dataclass(frozen=True)
class ParsedBulletSpec:
    """Intermediate extracted resume bullet prior to UUIDv7 ID assignment."""

    section_type: SectionType
    org_or_title: str
    date_range: str | None
    content_text: str
    skills_tags: tuple[str, ...] = ()
    sort_order: int = 0


@dataclass(frozen=True)
class ClearAllResult:
    """Outcome of API-003 workspace-wide personal data deletion (UC-003)."""

    cleared_services: tuple[str, ...]
    elapsed_ms: int
