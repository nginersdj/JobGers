"""Pure domain validation rules, India location normalization, and BR-001 bullet integrity."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import cast

from jobgers_shared.errors import DomainError

from services.profile.domain.entities import (
    VALID_EXPERIENCE_LEVELS,
    VALID_SECTION_TYPES,
    BulletEditInput,
    ParsedBulletSpec,
    PreferredLocations,
    ProfileUpdateInput,
    ResumeBullet,
    SectionType,
)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_FULL_NAME_LEN = 120
MAX_PHONE_LEN = 20
MAX_TITLES = 10
MAX_EXCLUSIONS = 50
MAX_ORG_OR_TITLE_LEN = 200
MAX_DATE_RANGE_LEN = 60
MIN_BULLET_CONTENT_LEN = 5
MAX_BULLET_CONTENT_LEN = 1000

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

INDIA_CITY_ALIASES: dict[str, str] = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "blr": "Bengaluru",
    "bombay": "Mumbai",
    "mumbai": "Mumbai",
    "gurgaon": "Gurugram",
    "gurugram": "Gurugram",
    "delhi": "New Delhi",
    "new delhi": "New Delhi",
    "delhi ncr": "Delhi NCR",
    "ncr": "Delhi NCR",
    "calcutta": "Kolkata",
    "kolkata": "Kolkata",
    "madras": "Chennai",
    "chennai": "Chennai",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
    "pune": "Pune",
    "noida": "Noida",
    "greater noida": "Greater Noida",
    "ahmedabad": "Ahmedabad",
    "kochi": "Kochi",
    "cochin": "Kochi",
    "trivandrum": "Thiruvananthapuram",
    "thiruvananthapuram": "Thiruvananthapuram",
    "jaipur": "Jaipur",
    "chandigarh": "Chandigarh",
    "indore": "Indore",
    "coimbatore": "Coimbatore",
    "remote": "Remote (India)",
    "remote (india)": "Remote (India)",
    "remote india": "Remote (India)",
}


def normalize_india_city(city: str) -> str:
    """Normalize whitespace and canonicalize common Indian city aliases (NFR-005)."""
    cleaned = " ".join(city.strip().split())
    if not cleaned:
        return ""
    return INDIA_CITY_ALIASES.get(cleaned.lower(), cleaned)


def _dedupe_preserving_order(items: Sequence[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        key = item.lower()
        if key not in seen:
            seen.add(key)
            result.append(item)
    return tuple(result)


def validate_profile_update(payload: ProfileUpdateInput) -> ProfileUpdateInput:
    """Validate MasterProfile preferences against Tech PRD §9.2 and FR-001."""
    full_name = payload.full_name.strip()
    if not 1 <= len(full_name) <= MAX_FULL_NAME_LEN:
        raise DomainError(
            "VALIDATION_ERROR",
            f"Full name must be between 1 and {MAX_FULL_NAME_LEN} characters",
            status_code=422,
        )

    email = payload.email.strip()
    if not EMAIL_RE.match(email):
        raise DomainError(
            "VALIDATION_ERROR",
            "Provide a valid email address",
            status_code=422,
        )

    phone = payload.phone.strip() if payload.phone is not None else None
    if phone == "":
        phone = None
    if phone is not None and len(phone) > MAX_PHONE_LEN:
        raise DomainError(
            "VALIDATION_ERROR",
            f"Phone number cannot exceed {MAX_PHONE_LEN} characters",
            status_code=422,
        )

    titles = _dedupe_preserving_order([t.strip() for t in payload.target_titles if t.strip()])
    if not 1 <= len(titles) <= MAX_TITLES:
        raise DomainError(
            "VALIDATION_ERROR",
            f"Target titles must contain between 1 and {MAX_TITLES} non-empty entries",
            status_code=422,
        )

    normalized_cities = _dedupe_preserving_order(
        [
            norm
            for raw_city in payload.preferred_locations.cities
            if (norm := normalize_india_city(raw_city))
        ]
    )
    if not normalized_cities and not payload.preferred_locations.remote_india:
        raise DomainError(
            "VALIDATION_ERROR",
            "Provide at least one preferred India location or enable remote_india",
            status_code=422,
        )

    if payload.experience_level not in VALID_EXPERIENCE_LEVELS:
        raise DomainError(
            "VALIDATION_ERROR",
            "Experience level must be one of Entry, Mid, Senior, Lead",
            status_code=422,
        )

    if payload.min_salary_inr is not None and payload.min_salary_inr < 0:
        raise DomainError(
            "VALIDATION_ERROR",
            "Minimum annual INR salary must be non-negative",
            status_code=422,
        )

    exclusions = tuple(item.strip() for item in payload.exclusions if item.strip())
    if len(exclusions) > MAX_EXCLUSIONS:
        raise DomainError(
            "VALIDATION_ERROR",
            f"Exclusions list cannot exceed {MAX_EXCLUSIONS} items",
            status_code=422,
        )

    return ProfileUpdateInput(
        full_name=full_name,
        email=email,
        phone=phone,
        target_titles=titles,
        preferred_locations=PreferredLocations(
            cities=normalized_cities,
            remote_india=payload.preferred_locations.remote_india,
        ),
        experience_level=payload.experience_level,
        min_salary_inr=payload.min_salary_inr,
        exclusions=exclusions,
    )


def _validate_bullet_fields(
    *,
    section_type: str,
    org_or_title: str,
    date_range: str | None,
    content_text: str,
    skills_tags: Sequence[str],
    sort_order: int,
) -> tuple[SectionType, str, str | None, str, tuple[str, ...], int]:
    if section_type not in VALID_SECTION_TYPES:
        raise DomainError(
            "VALIDATION_ERROR",
            f"Unsupported resume section_type: {section_type}",
            status_code=422,
        )
    cleaned_org = org_or_title.strip()
    if not 1 <= len(cleaned_org) <= MAX_ORG_OR_TITLE_LEN:
        raise DomainError(
            "VALIDATION_ERROR",
            f"org_or_title must be between 1 and {MAX_ORG_OR_TITLE_LEN} characters",
            status_code=422,
        )
    cleaned_date = date_range.strip() if date_range is not None else None
    if cleaned_date == "":
        cleaned_date = None
    if cleaned_date is not None and len(cleaned_date) > MAX_DATE_RANGE_LEN:
        raise DomainError(
            "VALIDATION_ERROR",
            f"date_range cannot exceed {MAX_DATE_RANGE_LEN} characters",
            status_code=422,
        )
    cleaned_content = content_text.strip()
    if not MIN_BULLET_CONTENT_LEN <= len(cleaned_content) <= MAX_BULLET_CONTENT_LEN:
        raise DomainError(
            "VALIDATION_ERROR",
            (
                f"Bullet content_text must be between {MIN_BULLET_CONTENT_LEN} "
                f"and {MAX_BULLET_CONTENT_LEN} characters"
            ),
            status_code=422,
        )
    if sort_order < 0:
        raise DomainError(
            "VALIDATION_ERROR",
            "Bullet sort_order must be non-negative",
            status_code=422,
        )
    normalized_tags = _dedupe_preserving_order(
        [tag.strip().lower() for tag in skills_tags if tag.strip()]
    )
    return (
        cast(SectionType, section_type),
        cleaned_org,
        cleaned_date,
        cleaned_content,
        normalized_tags,
        sort_order,
    )


def validate_bullet_edits(
    profile_id: str,
    existing_bullets: Sequence[ResumeBullet],
    edits: Sequence[BulletEditInput],
    id_factory: Callable[[], str],
) -> list[ResumeBullet]:
    """Validate UC-002 bullet edits while preserving existing UUIDv7 IDs (BR-001)."""
    existing_ids = {bullet.id for bullet in existing_bullets}
    seen_ids: set[str] = set()
    updated: list[ResumeBullet] = []

    for idx, edit in enumerate(edits):
        if edit.id is not None:
            if edit.id not in existing_ids:
                raise DomainError(
                    "VALIDATION_ERROR",
                    f"Unknown resume bullet id: {edit.id}",
                    status_code=422,
                )
            if edit.id in seen_ids:
                raise DomainError(
                    "VALIDATION_ERROR",
                    f"Duplicate resume bullet id in edit payload: {edit.id}",
                    status_code=422,
                )
            bullet_id = edit.id
            seen_ids.add(bullet_id)
        else:
            bullet_id = id_factory()

        sec, org, dt, content, tags, sort_order = _validate_bullet_fields(
            section_type=edit.section_type,
            org_or_title=edit.org_or_title,
            date_range=edit.date_range,
            content_text=edit.content_text,
            skills_tags=edit.skills_tags,
            sort_order=edit.sort_order if edit.sort_order >= 0 else idx,
        )
        updated.append(
            ResumeBullet(
                id=bullet_id,
                profile_id=profile_id,
                section_type=sec,
                org_or_title=org,
                date_range=dt,
                content_text=content,
                skills_tags=tags,
                sort_order=sort_order,
            )
        )

    return sorted(updated, key=lambda bullet: bullet.sort_order)


def build_bullets_from_specs(
    profile_id: str,
    specs: Sequence[ParsedBulletSpec],
    id_factory: Callable[[], str],
) -> list[ResumeBullet]:
    """Convert parsed resume bullet specs into canonical ResumeBullet entities (BR-001)."""
    bullets: list[ResumeBullet] = []
    for idx, spec in enumerate(specs):
        sec, org, dt, content, tags, sort_order = _validate_bullet_fields(
            section_type=spec.section_type,
            org_or_title=spec.org_or_title,
            date_range=spec.date_range,
            content_text=spec.content_text,
            skills_tags=spec.skills_tags,
            sort_order=spec.sort_order if spec.sort_order >= 0 else idx,
        )
        bullets.append(
            ResumeBullet(
                id=id_factory(),
                profile_id=profile_id,
                section_type=sec,
                org_or_title=org,
                date_range=dt,
                content_text=content,
                skills_tags=tags,
                sort_order=sort_order,
            )
        )
    return bullets
