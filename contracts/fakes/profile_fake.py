"""In-memory fake for SVC-001 (profile-service: API-001..API-003) with 18-bullet fixture."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from time import monotonic
from typing import Literal, Protocol

from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from pydantic import BaseModel, Field, field_validator

ExperienceLevel = Literal["Entry", "Mid", "Senior", "Lead"]
SectionType = Literal["experience", "project", "education", "skill", "cert"]

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
DEFAULT_PROFILE_ID = "01950000-0000-7000-8000-000000000001"
DEFAULT_UPDATED_AT = "2026-01-15T09:00:00Z"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ClearableFake(Protocol):
    """Protocol implemented by all service fakes supporting EVT-007 workspace wipe."""

    service_name: str

    def clear_data(self) -> None:
        """Delete all in-memory records owned by this fake."""
        ...


class ResumeBullet(BaseModel):
    """Canonical resume claim stored in SVC-001 (DB-001)."""

    id: str
    profile_id: str
    section_type: SectionType
    org_or_title: str = Field(min_length=1, max_length=200)
    date_range: str | None = Field(default=None, max_length=60)
    content_text: str = Field(min_length=5, max_length=1000)
    skills_tags: list[str] = Field(default_factory=list)
    sort_order: int = Field(default=0, ge=0)


class PreferredLocations(BaseModel):
    """Nested India city & remote-India search preferences (API-001)."""

    cities: list[str]
    remote_india: bool = True


class MasterProfile(BaseModel):
    """Singleton personal profile and search preferences (DB-001)."""

    id: str
    full_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3)
    phone: str | None = Field(default=None, max_length=20)
    target_titles: list[str]
    preferred_locations: PreferredLocations
    experience_level: ExperienceLevel
    min_salary_inr: int | None = Field(default=None, ge=0)
    exclusions: list[str] = Field(default_factory=list)
    source_blob_path: str | None = None
    updated_at: str


class ProfileUpdate(BaseModel):
    """Payload for API-001 PUT /v1/profile."""

    full_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3)
    phone: str | None = Field(default=None, max_length=20)
    target_titles: list[str]
    preferred_locations: PreferredLocations
    experience_level: ExperienceLevel
    min_salary_inr: int | None = None
    exclusions: list[str] = Field(default_factory=list)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        cleaned = value.strip()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Provide a valid email address")
        return cleaned


class BulletEdit(BaseModel):
    """Input item for UC-002 editing or reordering MasterProfile resume bullets."""

    id: str | None = None
    section_type: SectionType
    org_or_title: str = Field(min_length=1, max_length=200)
    date_range: str | None = Field(default=None, max_length=60)
    content_text: str = Field(min_length=5, max_length=1000)
    skills_tags: list[str] = Field(default_factory=list)
    sort_order: int = Field(default=0, ge=0)


class ProfileResponse(BaseModel):
    """Response DTO for API-001 GET/PUT /v1/profile."""

    profile: MasterProfile
    bullets: list[ResumeBullet]
    bullet_count: int


class ClearAllResponse(BaseModel):
    """Response DTO for API-003 POST /v1/data/clear-all."""

    cleared_services: list[str]
    elapsed_ms: int


def create_seeded_master_profile() -> MasterProfile:
    """Return a fresh copy of the seeded Indian software engineer MasterProfile."""
    return MasterProfile(
        id=DEFAULT_PROFILE_ID,
        full_name="Aarav Sharma",
        email="aarav.sharma@example.in",
        phone="+91-9876543210",
        target_titles=[
            "Senior Software Engineer",
            "Senior Backend Engineer",
            "Staff Software Engineer",
        ],
        preferred_locations=PreferredLocations(
            cities=["Bengaluru", "Hyderabad", "Pune"],
            remote_india=True,
        ),
        experience_level="Senior",
        min_salary_inr=3_200_000,
        exclusions=["CryptoGamblingLtd"],
        source_blob_path="blobs/profile/aarav-sharma-master-resume.pdf",
        updated_at=DEFAULT_UPDATED_AT,
    )


def create_seeded_resume_bullets(profile_id: str = DEFAULT_PROFILE_ID) -> list[ResumeBullet]:
    """Return 18 realistic Indian software engineer bullets across 3 past roles (BR-001)."""
    specs: list[tuple[str, str, str, list[str]]] = [
        # Role 1: Flipkart (2022-Present) - 6 bullets
        (
            "Senior Software Engineer, Flipkart (Bengaluru)",
            "2022-Present",
            (
                "Led a 6-engineer checkout reliability squad delivering UPI intent flows "
                "for 14M daily orders."
            ),
            ["python", "leadership", "mentoring", "upi", "microservices"],
        ),
        (
            "Senior Software Engineer, Flipkart (Bengaluru)",
            "2022-Present",
            (
                "Cut checkout service p99 latency from 420ms to 145ms using Redis "
                "read-through caching and async httpx pools."
            ),
            ["python", "redis", "asyncio", "performance"],
        ),
        (
            "Senior Software Engineer, Flipkart (Bengaluru)",
            "2022-Present",
            (
                "Designed idempotent Kafka order-event consumers processing 28,000 "
                "events/sec with zero duplicate charges."
            ),
            ["kafka", "distributed-systems", "python", "idempotency"],
        ),
        (
            "Senior Software Engineer, Flipkart (Bengaluru)",
            "2022-Present",
            (
                "Mentored 5 mid-level engineers through bi-weekly architecture design "
                "reviews and production readiness sign-offs."
            ),
            ["mentoring", "leadership", "architecture"],
        ),
        (
            "Senior Software Engineer, Flipkart (Bengaluru)",
            "2022-Present",
            (
                "Reduced monthly Sev-2 payment incidents by 62% by introducing automated "
                "circuit breakers and synthetic probes."
            ),
            ["observability", "reliability", "prometheus", "leadership"],
        ),
        (
            "Senior Software Engineer, Flipkart (Bengaluru)",
            "2022-Present",
            (
                "Coordinated cross-functional API contracts across Payments, Cart, and "
                "Risk teams during Big Billion Days."
            ),
            ["leadership", "api-design", "cross-functional"],
        ),
        # Role 2: Razorpay (2020-2022) - 6 bullets
        (
            "Software Engineer II, Razorpay (Bengaluru)",
            "2020-2022",
            (
                "Led a 3-engineer merchant settlements pod building T+1 NEFT/IMPS payout "
                "reconciliation pipelines."
            ),
            ["python", "leadership", "fintech", "postgresql"],
        ),
        (
            "Software Engineer II, Razorpay (Bengaluru)",
            "2020-2022",
            (
                "Partitioned 1.2B PostgreSQL ledger rows by settlement month, lowering "
                "batch report runtime by 74%."
            ),
            ["postgresql", "sql", "performance"],
        ),
        (
            "Software Engineer II, Razorpay (Bengaluru)",
            "2020-2022",
            (
                "Built deterministic webhook retry dispatcher with exponential backoff "
                "serving 18,000 Indian SMB merchants."
            ),
            ["python", "webhooks", "distributed-systems"],
        ),
        (
            "Software Engineer II, Razorpay (Bengaluru)",
            "2020-2022",
            (
                "Drove team-wide code review standards and type-checking adoption across "
                "4 core Python services."
            ),
            ["leadership", "python", "testing"],
        ),
        (
            "Software Engineer II, Razorpay (Bengaluru)",
            "2020-2022",
            (
                "Implemented structured JSON logging and PII redaction filters "
                "satisfying RBI audit compliance checks."
            ),
            ["security", "logging", "compliance"],
        ),
        (
            "Software Engineer II, Razorpay (Bengaluru)",
            "2020-2022",
            (
                "Owned on-call rotation handoffs and runbook automation, cutting mean "
                "time to recovery from 48m to 11m."
            ),
            ["reliability", "leadership", "docker"],
        ),
        # Role 3: Freshworks (2018-2020) - 6 bullets
        (
            "Software Engineer, Freshworks (Chennai)",
            "2018-2020",
            (
                "Built multi-tenant CRM ticket search endpoints serving 8,500 req/min "
                "with FastAPI and SQLite/FTS5 prototypes."
            ),
            ["fastapi", "python", "search"],
        ),
        (
            "Software Engineer, Freshworks (Chennai)",
            "2018-2020",
            (
                "Onboarded and mentored 4 junior backend engineers on REST contract "
                "testing and Git workflows."
            ),
            ["mentoring", "leadership", "rest"],
        ),
        (
            "Software Engineer, Freshworks (Chennai)",
            "2018-2020",
            (
                "Increased automated pytest suite coverage from 54% to 91% across "
                "customer notification workers."
            ),
            ["pytest", "python", "testing"],
        ),
        (
            "Software Engineer, Freshworks (Chennai)",
            "2018-2020",
            (
                "Implemented token-bucket rate limiting per tenant API key, preventing "
                "noisy-neighbor DB saturation."
            ),
            ["redis", "rate-limiting", "backend"],
        ),
        (
            "Software Engineer, Freshworks (Chennai)",
            "2018-2020",
            (
                "Collaborated with Product and QA leads to break down quarterly roadmap "
                "epics into backward-compatible migrations."
            ),
            ["leadership", "migrations", "cross-functional"],
        ),
        (
            "Software Engineer, Freshworks (Chennai)",
            "2018-2020",
            (
                "Automated weekly customer CSV/XLSX SLA exports handling 250,000 rows "
                "under 3 seconds."
            ),
            ["python", "openpyxl", "performance"],
        ),
    ]
    return [
        ResumeBullet(
            id=f"01950000-0000-7000-8000-{101 + idx:012d}",
            profile_id=profile_id,
            section_type="experience",
            org_or_title=org,
            date_range=date_range,
            content_text=text,
            skills_tags=tags,
            sort_order=idx,
        )
        for idx, (org, date_range, text, tags) in enumerate(specs)
    ]


class ProfileFake:
    """In-memory fake for SVC-001 (`API-001`..`API-003`)."""

    service_name: str = "profile-service"

    def __init__(self, *, seeded: bool = True) -> None:
        self._profile: MasterProfile | None = create_seeded_master_profile() if seeded else None
        self._bullets: list[ResumeBullet] = (
            create_seeded_resume_bullets(DEFAULT_PROFILE_ID) if seeded else []
        )
        self._upload_idempotency: dict[str, list[ResumeBullet]] = {}

    def get_profile(self) -> ProfileResponse:
        """Handle API-001 GET /v1/profile."""
        if self._profile is None:
            raise DomainError("PROFILE_NOT_FOUND", "Master profile has not been created yet", 404)
        bullets = sorted(self._bullets, key=lambda b: b.sort_order)
        return ProfileResponse(
            profile=self._profile.model_copy(deep=True),
            bullets=[b.model_copy(deep=True) for b in bullets],
            bullet_count=len(bullets),
        )

    def update_profile(self, payload: ProfileUpdate) -> ProfileResponse:
        """Handle API-001 PUT /v1/profile with validation."""
        full_name = payload.full_name.strip()
        if not 1 <= len(full_name) <= 120:
            raise DomainError(
                "VALIDATION_ERROR",
                "Full name must be between 1 and 120 characters",
                422,
            )
        phone = payload.phone.strip() if payload.phone is not None else None
        if phone == "":
            phone = None
        if phone is not None and len(phone) > 20:
            raise DomainError(
                "VALIDATION_ERROR",
                "Phone number cannot exceed 20 characters",
                422,
            )
        titles = [t.strip() for t in payload.target_titles if t.strip()]
        if not 1 <= len(titles) <= 10:
            raise DomainError(
                "VALIDATION_ERROR",
                "Target titles must contain between 1 and 10 non-empty entries",
                422,
            )
        locations = [loc.strip() for loc in payload.preferred_locations.cities if loc.strip()]
        if not locations and not payload.preferred_locations.remote_india:
            raise DomainError(
                "VALIDATION_ERROR",
                "Provide at least one preferred India location or enable remote_india",
                422,
            )
        if len(payload.exclusions) > 50:
            raise DomainError(
                "VALIDATION_ERROR",
                "Exclusions list cannot exceed 50 items",
                422,
            )
        if payload.min_salary_inr is not None and payload.min_salary_inr < 0:
            raise DomainError(
                "VALIDATION_ERROR",
                "Minimum annual INR salary must be non-negative",
                422,
            )

        profile_id = self._profile.id if self._profile is not None else new_uuid7()
        source_blob = self._profile.source_blob_path if self._profile is not None else None
        self._profile = MasterProfile(
            id=profile_id,
            full_name=full_name,
            email=payload.email.strip(),
            phone=phone,
            target_titles=titles,
            preferred_locations=PreferredLocations(
                cities=locations,
                remote_india=payload.preferred_locations.remote_india,
            ),
            experience_level=payload.experience_level,
            min_salary_inr=payload.min_salary_inr,
            exclusions=list(payload.exclusions),
            source_blob_path=source_blob,
            updated_at=datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        return self.get_profile()

    def update_bullets(self, edits: Sequence[BulletEdit | ResumeBullet]) -> ProfileResponse:
        """Handle UC-002 bullet edits/reordering while preserving existing UUIDv7 IDs (BR-001)."""
        if self._profile is None:
            raise DomainError(
                "PROFILE_NOT_FOUND",
                "Master profile must exist before editing resume bullets",
                404,
            )

        existing_ids = {bullet.id for bullet in self._bullets}
        seen_ids: set[str] = set()
        updated: list[ResumeBullet] = []

        for idx, edit in enumerate(edits):
            if edit.id is not None:
                if edit.id not in existing_ids:
                    raise DomainError(
                        "VALIDATION_ERROR",
                        f"Unknown resume bullet id: {edit.id}",
                        422,
                    )
                if edit.id in seen_ids:
                    raise DomainError(
                        "VALIDATION_ERROR",
                        f"Duplicate resume bullet id in edit payload: {edit.id}",
                        422,
                    )
                bullet_id = edit.id
                seen_ids.add(bullet_id)
            else:
                bullet_id = new_uuid7()

            cleaned_org = edit.org_or_title.strip()
            cleaned_content = edit.content_text.strip()
            if not 1 <= len(cleaned_org) <= 200 or not 5 <= len(cleaned_content) <= 1000:
                raise DomainError(
                    "VALIDATION_ERROR",
                    "Bullet org_or_title or content_text length is out of bounds",
                    422,
                )

            cleaned_date = edit.date_range.strip() if edit.date_range is not None else None
            if cleaned_date == "":
                cleaned_date = None
            tags = list(
                dict.fromkeys(tag.strip().lower() for tag in edit.skills_tags if tag.strip())
            )
            sort_order = edit.sort_order if edit.sort_order >= 0 else idx
            updated.append(
                ResumeBullet(
                    id=bullet_id,
                    profile_id=self._profile.id,
                    section_type=edit.section_type,
                    org_or_title=cleaned_org,
                    date_range=cleaned_date,
                    content_text=cleaned_content,
                    skills_tags=tags,
                    sort_order=sort_order,
                )
            )

        self._bullets = sorted(updated, key=lambda bullet: bullet.sort_order)
        return self.get_profile()

    def upload_resume(
        self,
        *,
        raw_text: str | None = None,
        file_bytes: bytes | None = None,
        filename: str | None = None,
        idempotency_key: str | None = None,
    ) -> list[ResumeBullet]:
        """Handle API-002 POST /v1/profile/resume/upload while preserving preferences on error."""
        if idempotency_key and idempotency_key in self._upload_idempotency:
            return [b.model_copy(deep=True) for b in self._upload_idempotency[idempotency_key]]

        if file_bytes is not None:
            if len(file_bytes) > MAX_UPLOAD_BYTES:
                raise DomainError(
                    "FILE_TOO_LARGE",
                    "Uploaded resume exceeds the 10 MB limit",
                    413,
                )
            if not file_bytes.strip():
                raise DomainError(
                    "INVALID_RESUME_FILE",
                    "Uploaded resume file is empty or unreadable",
                    422,
                )
            decoded = file_bytes.decode("utf-8", errors="ignore").strip()
            text_source = decoded if len(decoded) >= 5 else ""
        else:
            text_source = (raw_text or "").strip()

        if not text_source:
            raise DomainError(
                "INVALID_RESUME_FILE",
                "Resume content is empty or could not be parsed",
                422,
            )

        lines = [line.strip(" -*\t") for line in text_source.splitlines() if len(line.strip()) >= 5]
        if not lines:
            raise DomainError(
                "INVALID_RESUME_FILE",
                "No valid resume bullet points found in uploaded resume",
                422,
            )

        if self._profile is None:
            self._profile = create_seeded_master_profile()
            self._profile.id = new_uuid7()

        if filename:
            self._profile.source_blob_path = f"blobs/profile/{filename}"

        parsed_bullets = [
            ResumeBullet(
                id=new_uuid7(),
                profile_id=self._profile.id,
                section_type="experience",
                org_or_title="Uploaded Resume Experience",
                date_range=None,
                content_text=line[:1000],
                skills_tags=[],
                sort_order=idx,
            )
            for idx, line in enumerate(lines)
        ]
        self._bullets = parsed_bullets
        if idempotency_key:
            self._upload_idempotency[idempotency_key] = [
                b.model_copy(deep=True) for b in parsed_bullets
            ]
        return [b.model_copy(deep=True) for b in parsed_bullets]

    def clear_data(self) -> None:
        """Clear all profile data and resume bullets (EVT-007)."""
        self._profile = None
        self._bullets.clear()
        self._upload_idempotency.clear()

    def clear_all(
        self,
        *,
        confirm: bool,
        target_fakes: Iterable[ClearableFake] = (),
    ) -> ClearAllResponse:
        """Handle API-003 POST /v1/data/clear-all cascading across services."""
        if not confirm:
            raise DomainError(
                "CONFIRMATION_REQUIRED",
                "Explicit confirmation {confirm: true} is required to clear all personal data",
                400,
            )
        start = monotonic()
        cleared: list[str] = [self.service_name]
        self.clear_data()
        for fake in target_fakes:
            if fake is self:
                continue
            fake.clear_data()
            cleared.append(fake.service_name)
        elapsed_ms = max(1, int((monotonic() - start) * 1000))
        return ClearAllResponse(cleared_services=cleared, elapsed_ms=elapsed_ms)
