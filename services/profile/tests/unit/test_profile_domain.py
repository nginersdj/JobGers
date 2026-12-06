"""Unit tests for SVC-001 profile-service domain rules, parser, config, and use cases."""

from __future__ import annotations

import io
import uuid
import zipfile
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest
from docx import Document
from jobgers_shared.core_ports import FrozenClock, TempStorage
from jobgers_shared.errors import DomainError
from jobgers_shared.outbox import InMemoryEventBus

from services.profile.adapters.file_parser import ResumeFileParser
from services.profile.application.config import ProfileSettings
from services.profile.application.resume_parser import parse_resume_text
from services.profile.application.use_cases import ProfileService
from services.profile.domain.entities import (
    BulletEditInput,
    ExperienceLevel,
    MasterProfile,
    ParsedBulletSpec,
    PreferredLocations,
    ProfileUpdateInput,
    ResumeBullet,
    SectionType,
)
from services.profile.domain.rules import (
    MAX_UPLOAD_BYTES,
    build_bullets_from_specs,
    normalize_india_city,
    validate_bullet_edits,
    validate_profile_update,
)
from services.profile.ports.peer_notifier import FanoutOutcome

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
FROZEN_TIME = datetime(2026, 2, 10, 9, 30, 0, tzinfo=UTC)


class InMemoryProfileRepository:
    """In-memory ProfileRepository test double for isolated unit tests."""

    def __init__(self, *, ready: bool = True) -> None:
        self.ready = ready
        self.profile: MasterProfile | None = None
        self.bullets: list[ResumeBullet] = []
        self.idempotent_uploads: dict[str, list[ResumeBullet]] = {}
        self.wipe_calls = 0

    async def check_ready(self) -> bool:
        return self.ready

    async def get_profile(self) -> tuple[MasterProfile, list[ResumeBullet]] | None:
        if self.profile is None:
            return None
        return self.profile, list(self.bullets)

    async def save_profile(self, profile: MasterProfile) -> MasterProfile:
        self.profile = profile
        return profile

    async def replace_bullets(
        self,
        profile_id: str,
        bullets: Sequence[ResumeBullet],
    ) -> list[ResumeBullet]:
        assert self.profile is not None and self.profile.id == profile_id
        self.bullets = sorted(bullets, key=lambda b: b.sort_order)
        return list(self.bullets)

    async def update_source_blob_path(
        self,
        profile_id: str,
        blob_path: str,
        updated_at: datetime,
    ) -> None:
        if self.profile is not None and self.profile.id == profile_id:
            self.profile = MasterProfile(
                id=self.profile.id,
                full_name=self.profile.full_name,
                email=self.profile.email,
                phone=self.profile.phone,
                target_titles=self.profile.target_titles,
                preferred_locations=self.profile.preferred_locations,
                experience_level=self.profile.experience_level,
                min_salary_inr=self.profile.min_salary_inr,
                exclusions=self.profile.exclusions,
                source_blob_path=blob_path,
                updated_at=updated_at,
            )

    async def get_idempotent_upload(self, idempotency_key: str) -> list[ResumeBullet] | None:
        cached = self.idempotent_uploads.get(idempotency_key)
        return list(cached) if cached is not None else None

    async def save_idempotent_upload(
        self,
        idempotency_key: str,
        bullets: Sequence[ResumeBullet],
    ) -> None:
        self.idempotent_uploads[idempotency_key] = list(bullets)

    async def wipe_all(self) -> int:
        self.wipe_calls += 1
        count = (1 if self.profile is not None else 0) + len(self.bullets)
        self.profile = None
        self.bullets.clear()
        self.idempotent_uploads.clear()
        return count


class FakeClearFanout:
    """In-memory DataClearFanout double with configurable peer outcome."""

    def __init__(self, outcome: FanoutOutcome | None = None) -> None:
        self.outcome = outcome or FanoutOutcome(
            cleared_services=("discovery-service", "pack-service"),
            failed_services={},
        )
        self.calls: list[tuple[str, str, datetime]] = []

    async def broadcast_data_clear(
        self,
        event_id: str,
        correlation_id: str,
        requested_at: datetime,
    ) -> FanoutOutcome:
        self.calls.append((event_id, correlation_id, requested_at))
        return self.outcome


@pytest.fixture
def temp_storage() -> Iterator[TempStorage]:
    storage = TempStorage(max_bytes=MAX_UPLOAD_BYTES)
    try:
        yield storage
    finally:
        storage.cleanup()


def _make_service(
    *,
    storage: TempStorage,
    repo: InMemoryProfileRepository | None = None,
    fanout: FakeClearFanout | None = None,
    event_bus: InMemoryEventBus | None = None,
    with_file_parser: bool = True,
) -> tuple[ProfileService, InMemoryProfileRepository, FakeClearFanout, InMemoryEventBus]:
    resolved_repo = repo or InMemoryProfileRepository()
    resolved_fanout = fanout or FakeClearFanout()
    resolved_bus = event_bus or InMemoryEventBus()
    service = ProfileService(
        repo=resolved_repo,
        storage=storage,
        clock=FrozenClock(FROZEN_TIME),
        clear_fanout=resolved_fanout,
        event_bus=resolved_bus,
        text_extractor=ResumeFileParser() if with_file_parser else None,
        max_upload_bytes=MAX_UPLOAD_BYTES,
    )
    return service, resolved_repo, resolved_fanout, resolved_bus


def _sample_profile_input(
    *,
    cities: tuple[str, ...] = ("Bangalore", "Gurgaon", "Bombay"),
    remote_india: bool = True,
    min_salary_inr: int | None = 3_000_000,
) -> ProfileUpdateInput:
    return ProfileUpdateInput(
        full_name="Aarav Sharma",
        email="aarav.sharma@example.in",
        phone="+91-9876543210",
        target_titles=("Senior Software Engineer", "Backend Engineer"),
        preferred_locations=PreferredLocations(cities=cities, remote_india=remote_india),
        experience_level="Senior",
        min_salary_inr=min_salary_inr,
        exclusions=("SpamCorp",),
    )


def _assert_uuid7(value: str) -> None:
    parsed = uuid.UUID(value)
    assert parsed.version == 7
    assert (parsed.int >> 62) & 0b11 == 0b10


async def test_FR001_AC1_save_valid_resume_and_preferences(temp_storage: TempStorage) -> None:
    """FR-001.AC1 + NFR-005: Saving valid preferences & resume returns UUIDv7 bullets."""
    service, _repo, _fanout, _bus = _make_service(storage=temp_storage)

    profile, initial_bullets = await service.upsert_profile(_sample_profile_input())
    assert initial_bullets == []
    assert profile.preferred_locations.cities == ("Bengaluru", "Gurugram", "Mumbai")
    assert profile.preferred_locations.remote_india is True
    _assert_uuid7(profile.id)

    resume_bytes = (FIXTURES_DIR / "valid_resume.pdf").read_bytes()
    bullets = await service.upload_resume(
        file_bytes=resume_bytes,
        filename="aarav-master.pdf",
    )
    assert len(bullets) >= 2
    for bullet in bullets:
        _assert_uuid7(bullet.id)
        assert bullet.profile_id == profile.id

    loaded_profile, loaded_bullets = await service.get_profile()
    assert loaded_profile.id == profile.id
    assert loaded_profile.source_blob_path == f"blobs/profile/{profile.id}/aarav-master.pdf"
    assert [b.id for b in loaded_bullets] == [b.id for b in bullets]


async def test_FR001_AC2_reject_corrupt_or_oversized_file_preserves_prefs(
    temp_storage: TempStorage,
) -> None:
    """FR-001.AC2 + EC-004 + SEC-007: Reject bad upload without clobbering preferences."""
    service, _repo, _fanout, _bus = _make_service(storage=temp_storage)
    saved_profile, _ = await service.upsert_profile(
        _sample_profile_input(cities=("Pune", "Hyderabad"), min_salary_inr=2_800_000)
    )
    valid_bullets = await service.upload_resume(
        file_bytes=(FIXTURES_DIR / "valid_18_bullets.txt").read_bytes(),
        filename="valid_18_bullets.txt",
    )
    original_ids = [b.id for b in valid_bullets]

    # Corrupt PDF
    with pytest.raises(DomainError) as corrupt_exc:
        await service.upload_resume(
            file_bytes=(FIXTURES_DIR / "corrupt_resume.pdf").read_bytes(),
            filename="corrupt_resume.pdf",
        )
    assert corrupt_exc.value.status_code == 422
    assert corrupt_exc.value.code == "INVALID_RESUME_FILE"

    # Oversized (> 10 MB) dynamically generated payload
    oversized = b"a" * (MAX_UPLOAD_BYTES + 1)
    with pytest.raises(DomainError) as big_exc:
        await service.upload_resume(file_bytes=oversized, filename="huge.txt")
    assert big_exc.value.status_code == 413
    assert big_exc.value.code == "FILE_TOO_LARGE"

    # Existing preferences & bullets must remain intact
    current_profile, current_bullets = await service.get_profile()
    assert current_profile.full_name == saved_profile.full_name
    assert current_profile.preferred_locations.cities == ("Pune", "Hyderabad")
    assert current_profile.min_salary_inr == 2_800_000
    assert (
        current_profile.source_blob_path == f"blobs/profile/{saved_profile.id}/valid_18_bullets.txt"
    )
    assert [b.id for b in current_bullets] == original_ids


async def test_BR001_master_bullet_ids_18_bullet_example(temp_storage: TempStorage) -> None:
    """BR-001 + UC-002: 18-bullet worked example preserves unique UUIDv7 IDs on edit."""
    service, _repo, _fanout, _bus = _make_service(storage=temp_storage)
    await service.upsert_profile(_sample_profile_input())

    bullets = await service.upload_resume(
        file_bytes=(FIXTURES_DIR / "valid_18_bullets.txt").read_bytes(),
        filename="valid_18_bullets.txt",
    )

    assert len(bullets) == 18
    bullet_ids = [b.id for b in bullets]
    assert len(set(bullet_ids)) == 18
    for bid in bullet_ids:
        _assert_uuid7(bid)

    orgs = [b.org_or_title for b in bullets]
    assert sum("Flipkart" in org for org in orgs) == 6
    assert sum("Razorpay" in org for org in orgs) == 6
    assert sum("Freshworks" in org for org in orgs) == 6
    assert all("public speaking" not in b.content_text.lower() for b in bullets)

    # UC-002: Reorder and edit one bullet while adding one new bullet -> existing IDs preserved
    first_bullet = bullets[0]
    second_bullet = bullets[1]
    edits = [
        BulletEditInput(
            id=second_bullet.id,
            section_type=second_bullet.section_type,
            org_or_title=second_bullet.org_or_title,
            date_range=second_bullet.date_range,
            content_text=(
                "Cut checkout p99 latency from 420ms to 135ms using Redis read-through cache."
            ),
            skills_tags=("python", "redis", "performance"),
            sort_order=0,
        ),
        BulletEditInput(
            id=first_bullet.id,
            section_type=first_bullet.section_type,
            org_or_title=first_bullet.org_or_title,
            date_range=first_bullet.date_range,
            content_text=first_bullet.content_text,
            skills_tags=first_bullet.skills_tags,
            sort_order=1,
        ),
        BulletEditInput(
            id=None,
            section_type="project",
            org_or_title="Open Source CLI",
            date_range="2025",
            content_text="Built fast SQLite WAL migration verifier in Python.",
            skills_tags=("python", "sqlite"),
            sort_order=2,
        ),
    ]
    _, updated_bullets = await service.update_bullets(edits)
    assert len(updated_bullets) == 3
    assert updated_bullets[0].id == second_bullet.id
    assert "135ms" in updated_bullets[0].content_text
    assert updated_bullets[1].id == first_bullet.id
    assert updated_bullets[2].id not in set(bullet_ids)
    _assert_uuid7(updated_bullets[2].id)


async def test_EC004_empty_corrupt_and_oversized_resume_rejected(
    temp_storage: TempStorage,
) -> None:
    """EC-004 + SEC-007: Empty, corrupt, disguised PDF, and >10 MB uploads are all rejected."""
    service, _repo, _fanout, _bus = _make_service(storage=temp_storage)

    cases: list[tuple[bytes, str, int, str]] = [
        (
            (FIXTURES_DIR / "empty_resume.txt").read_bytes(),
            "empty_resume.txt",
            422,
            "INVALID_RESUME_FILE",
        ),
        (
            (FIXTURES_DIR / "corrupt_resume.pdf").read_bytes(),
            "corrupt_resume.pdf",
            422,
            "INVALID_RESUME_FILE",
        ),
        (
            (FIXTURES_DIR / "fake_pdf_text.pdf").read_bytes(),
            "fake_pdf_text.pdf",
            422,
            "INVALID_RESUME_FILE",
        ),
        (b"a" * (MAX_UPLOAD_BYTES + 1), "oversized.txt", 413, "FILE_TOO_LARGE"),
    ]

    for payload, filename, expected_status, expected_code in cases:
        with pytest.raises(DomainError) as exc_info:
            await service.upload_resume(file_bytes=payload, filename=filename)
        assert exc_info.value.status_code == expected_status
        assert exc_info.value.code == expected_code

    # Profile should not have been auto-created when every upload failed
    with pytest.raises(DomainError) as missing_exc:
        await service.get_profile()
    assert missing_exc.value.status_code == 404


def test_NFR005_india_city_aliases_normalized() -> None:
    """NFR-005: Indian city aliases normalize deterministically and preserve deduplicated order."""
    assert normalize_india_city("  bangalore ") == "Bengaluru"
    assert normalize_india_city("BLR") == "Bengaluru"
    assert normalize_india_city("Gurgaon") == "Gurugram"
    assert normalize_india_city("Bombay") == "Mumbai"
    assert normalize_india_city("Calcutta") == "Kolkata"
    assert normalize_india_city("madras") == "Chennai"
    assert normalize_india_city("Delhi") == "New Delhi"
    assert normalize_india_city("ncr") == "Delhi NCR"
    assert normalize_india_city("Cochin") == "Kochi"
    assert normalize_india_city("Trivandrum") == "Thiruvananthapuram"
    assert normalize_india_city("   ") == ""

    validated = validate_profile_update(
        _sample_profile_input(
            cities=("Bangalore", "blr", "Gurgaon", "Bombay", "  ", "Pune"),
            remote_india=False,
        )
    )
    assert validated.preferred_locations.cities == ("Bengaluru", "Gurugram", "Mumbai", "Pune")


@pytest.mark.parametrize(
    "mutated",
    [
        ProfileUpdateInput(
            full_name="   ",
            email="aarav@example.in",
            phone=None,
            target_titles=("Engineer",),
            preferred_locations=PreferredLocations(cities=("Bengaluru",), remote_india=True),
            experience_level="Mid",
            min_salary_inr=None,
        ),
        ProfileUpdateInput(
            full_name="A" * 121,
            email="aarav@example.in",
            phone=None,
            target_titles=("Engineer",),
            preferred_locations=PreferredLocations(cities=("Bengaluru",), remote_india=True),
            experience_level="Mid",
            min_salary_inr=None,
        ),
        ProfileUpdateInput(
            full_name="Aarav",
            email="not-an-email",
            phone=None,
            target_titles=("Engineer",),
            preferred_locations=PreferredLocations(cities=("Bengaluru",), remote_india=True),
            experience_level="Mid",
            min_salary_inr=None,
        ),
        ProfileUpdateInput(
            full_name="Aarav",
            email="aarav@example.in",
            phone="+91-9876543210-1234567",
            target_titles=("Engineer",),
            preferred_locations=PreferredLocations(cities=("Bengaluru",), remote_india=True),
            experience_level="Mid",
            min_salary_inr=None,
        ),
        ProfileUpdateInput(
            full_name="Aarav",
            email="aarav@example.in",
            phone=None,
            target_titles=(),
            preferred_locations=PreferredLocations(cities=("Bengaluru",), remote_india=True),
            experience_level="Mid",
            min_salary_inr=None,
        ),
        ProfileUpdateInput(
            full_name="Aarav",
            email="aarav@example.in",
            phone=None,
            target_titles=tuple(f"Role {i}" for i in range(11)),
            preferred_locations=PreferredLocations(cities=("Bengaluru",), remote_india=True),
            experience_level="Mid",
            min_salary_inr=None,
        ),
        ProfileUpdateInput(
            full_name="Aarav",
            email="aarav@example.in",
            phone=None,
            target_titles=("Engineer",),
            preferred_locations=PreferredLocations(cities=(), remote_india=False),
            experience_level="Mid",
            min_salary_inr=None,
        ),
        ProfileUpdateInput(
            full_name="Aarav",
            email="aarav@example.in",
            phone=None,
            target_titles=("Engineer",),
            preferred_locations=PreferredLocations(cities=(), remote_india=True),
            experience_level=cast(ExperienceLevel, "Principal"),
            min_salary_inr=None,
        ),
        ProfileUpdateInput(
            full_name="Aarav",
            email="aarav@example.in",
            phone=None,
            target_titles=("Engineer",),
            preferred_locations=PreferredLocations(cities=(), remote_india=True),
            experience_level="Mid",
            min_salary_inr=-1,
        ),
        ProfileUpdateInput(
            full_name="Aarav",
            email="aarav@example.in",
            phone=None,
            target_titles=("Engineer",),
            preferred_locations=PreferredLocations(cities=(), remote_india=True),
            experience_level="Mid",
            min_salary_inr=0,
            exclusions=tuple(f"ExcludedCo{i}" for i in range(51)),
        ),
    ],
)
def test_FR001_validation_error_edge_cases(mutated: ProfileUpdateInput) -> None:
    """FR-001: Invalid MasterProfile payloads raise 422 VALIDATION_ERROR."""
    with pytest.raises(DomainError) as exc_info:
        validate_profile_update(mutated)
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "VALIDATION_ERROR"


def test_FR001_blank_phone_and_remote_india_only_accepted() -> None:
    """FR-001: Blank phone normalizes to None and remote_india=True accepts empty cities."""
    validated = validate_profile_update(
        ProfileUpdateInput(
            full_name="  Meera Nair  ",
            email="  meera@example.in ",
            phone="   ",
            target_titles=("Backend Engineer", "backend engineer"),
            preferred_locations=PreferredLocations(cities=(), remote_india=True),
            experience_level="Lead",
            min_salary_inr=0,
            exclusions=("  BadCorp  ", ""),
        )
    )
    assert validated.full_name == "Meera Nair"
    assert validated.email == "meera@example.in"
    assert validated.phone is None
    assert validated.target_titles == ("Backend Engineer",)
    assert validated.exclusions == ("BadCorp",)


def test_BR001_bullet_validation_errors() -> None:
    """BR-001 + UC-002: Reject unknown/duplicate bullet IDs and out-of-bounds bullet fields."""
    existing = [
        ResumeBullet(
            id="01950000-0000-7000-8000-000000000101",
            profile_id="01950000-0000-7000-8000-000000000001",
            section_type="experience",
            org_or_title="Flipkart",
            date_range="2022-Present",
            content_text="Built checkout services with Python.",
            skills_tags=("python",),
            sort_order=0,
        )
    ]
    counter = 0

    def next_id() -> str:
        nonlocal counter
        counter += 1
        return f"01950000-0000-7000-8000-{200 + counter:012d}"

    with pytest.raises(DomainError, match="Unknown resume bullet id"):
        validate_bullet_edits(
            existing[0].profile_id,
            existing,
            [
                BulletEditInput(
                    id="01950000-0000-7000-8000-999999999999",
                    section_type="experience",
                    org_or_title="Flipkart",
                    date_range=None,
                    content_text="Built checkout services with Python.",
                )
            ],
            next_id,
        )

    with pytest.raises(DomainError, match="Duplicate resume bullet id"):
        validate_bullet_edits(
            existing[0].profile_id,
            existing,
            [
                BulletEditInput(
                    id=existing[0].id,
                    section_type="experience",
                    org_or_title="Flipkart",
                    date_range=None,
                    content_text="Built checkout services with Python.",
                    sort_order=0,
                ),
                BulletEditInput(
                    id=existing[0].id,
                    section_type="experience",
                    org_or_title="Flipkart",
                    date_range=None,
                    content_text="Duplicate reference to same bullet.",
                    sort_order=1,
                ),
            ],
            next_id,
        )

    invalid_specs = [
        ParsedBulletSpec(
            section_type=cast(SectionType, "invalid"),
            org_or_title="Org",
            date_range=None,
            content_text="Valid content length here.",
        ),
        ParsedBulletSpec(
            section_type="experience",
            org_or_title=" ",
            date_range=None,
            content_text="Valid content length here.",
        ),
        ParsedBulletSpec(
            section_type="experience",
            org_or_title="Org",
            date_range="x" * 61,
            content_text="Valid content length here.",
        ),
        ParsedBulletSpec(
            section_type="experience",
            org_or_title="Org",
            date_range="   ",
            content_text="tiny",
        ),
    ]
    for spec in invalid_specs:
        with pytest.raises(DomainError) as exc_info:
            build_bullets_from_specs("01950000-0000-7000-8000-000000000001", [spec], next_id)
        assert exc_info.value.code == "VALIDATION_ERROR"

    # Negative sort_order on ParsedBulletSpec falls back to enumeration index
    built = build_bullets_from_specs(
        "01950000-0000-7000-8000-000000000001",
        [
            ParsedBulletSpec(
                section_type="experience",
                org_or_title="Org",
                date_range="  ",
                content_text="Valid content length here.",
                skills_tags=("Python", "python", " "),
                sort_order=-1,
            )
        ],
        next_id,
    )
    assert len(built) == 1
    assert built[0].sort_order == 0
    assert built[0].date_range is None
    assert built[0].skills_tags == ("python",)


async def test_UC002_and_UC003_use_cases_and_partial_clear_error(
    temp_storage: TempStorage,
) -> None:
    """UC-002 + UC-003: Readiness, missing profile error, confirm check, and partial clear."""
    service, repo, _fanout, bus = _make_service(storage=temp_storage)
    assert await service.check_ready() is True

    with pytest.raises(DomainError) as missing_edit:
        await service.update_bullets([])
    assert missing_edit.value.status_code == 404

    with pytest.raises(DomainError) as no_confirm:
        await service.clear_all_personal_data(
            confirm=False,
            correlation_id="01950000-0000-7000-8000-000000000777",
        )
    assert no_confirm.value.status_code == 400
    assert no_confirm.value.code == "CONFIRMATION_REQUIRED"

    # Seed profile & upload with Idempotency-Key + raw_text branch + fallback UTF-8 extractor
    await service.upsert_profile(_sample_profile_input())
    bullets_first = await service.upload_resume(
        raw_text=(
            "Experience\nAcme Corp (2023-2025)\n- Built resilient FastAPI microservices in Python."
        ),
        idempotency_key="idem-key-1",
    )
    bullets_replay = await service.upload_resume(
        raw_text="Different text should be ignored on idempotent replay",
        idempotency_key="idem-key-1",
    )
    assert [b.id for b in bullets_first] == [b.id for b in bullets_replay]

    # Missing both raw_text and file_bytes
    with pytest.raises(DomainError) as empty_req:
        await service.upload_resume()
    assert empty_req.value.status_code == 422

    # Plain UTF-8 fallback when text_extractor=None
    plain_service, _, _, _ = _make_service(storage=temp_storage, repo=repo, with_file_parser=False)
    utf8_bullets = await plain_service.upload_resume(
        file_bytes=b"Experience\nBeta Ltd (2024-Present)\n- Scaled async SQLite services.",
        filename="resume.txt",
    )
    assert len(utf8_bullets) == 1
    with pytest.raises(DomainError) as bad_utf8:
        await plain_service.upload_resume(file_bytes=b"\xff\xfe\xfd", filename="bad.txt")
    assert bad_utf8.value.status_code == 422

    # Clear all succeeds and emits EVT-007
    result = await service.clear_all_personal_data(
        confirm=True,
        correlation_id="01950000-0000-7000-8000-000000000888",
    )
    assert result.cleared_services == ("profile-service", "discovery-service", "pack-service")
    assert result.elapsed_ms >= 1
    assert repo.wipe_calls == 1
    assert len(bus.published) == 1
    assert bus.published[0].event_type == "workspace.data_clear_requested.v1"

    # Partial failure reports unreachable peers cleanly
    failing_fanout = FakeClearFanout(
        FanoutOutcome(
            cleared_services=("discovery-service",),
            failed_services={"tracker-service": "HTTP 503", "pack-service": "timeout after 4.0s"},
        )
    )
    failing_service, _, _, _ = _make_service(storage=temp_storage, fanout=failing_fanout)
    with pytest.raises(DomainError) as partial_exc:
        await failing_service.clear_all_personal_data(
            confirm=True,
            correlation_id="01950000-0000-7000-8000-000000000999",
        )
    assert partial_exc.value.status_code == 500
    assert partial_exc.value.code == "PARTIAL_CLEAR_ERROR"
    assert "pack-service" in partial_exc.value.message
    assert "tracker-service" in partial_exc.value.message


def test_resume_file_parser_formats_and_errors() -> None:
    """SEC-007: ResumeFileParser validates extensions, magic bytes, DOCX tables, and UTF-8 text."""
    parser = ResumeFileParser(max_upload_bytes=MAX_UPLOAD_BYTES)

    # Valid DOCX fixture + table extraction
    docx_bytes = (FIXTURES_DIR / "valid_resume.docx").read_bytes()
    extracted_docx = parser.extract_text("valid_resume.docx", docx_bytes)
    assert "Razorpay" in extracted_docx

    # DOCX with table rows and no filename (magic-byte inference -> .docx)
    table_doc = Document()
    table = table_doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Projects"
    table.cell(0, 1).text = "Built async telemetry pipeline"
    table_buf = io.BytesIO()
    table_doc.save(table_buf)
    assert "Built async telemetry pipeline" in parser.extract_text(None, table_buf.getvalue())

    # Valid MD + inferred plain text
    md_text = parser.extract_text("resume.md", b"# Experience\n- Built Python APIs.\n")
    assert "Built Python APIs" in md_text
    assert "Built Python APIs" in parser.extract_text(None, b"- Built Python APIs.\n")

    # Unsupported extension
    with pytest.raises(DomainError, match="Unsupported resume file extension"):
        parser.extract_text("malware.exe", b"MZ-not-a-resume")

    # DOCX with bad ZIP magic
    with pytest.raises(DomainError, match="DOCX magic-byte"):
        parser.extract_text("fake.docx", b"not a zip archive")

    # ZIP with PK magic but missing word/document.xml
    bad_zip_buf = io.BytesIO()
    with zipfile.ZipFile(bad_zip_buf, "w") as zf:
        zf.writestr("hello.txt", "world")
    with pytest.raises(DomainError, match="corrupted or unreadable"):
        parser.extract_text("missing_xml.docx", bad_zip_buf.getvalue())

    # Empty DOCX (valid structure but no text)
    empty_doc_buf = io.BytesIO()
    Document().save(empty_doc_buf)
    with pytest.raises(DomainError, match="no readable text"):
        parser.extract_text("empty.docx", empty_doc_buf.getvalue())

    # Binary null bytes / invalid UTF-8 in .txt
    with pytest.raises(DomainError, match="invalid binary content"):
        parser.extract_text("bin.txt", b"hello\x00world")
    with pytest.raises(DomainError, match="valid UTF-8"):
        parser.extract_text("latin.txt", b"\xff\xfehello")


def test_resume_parser_sections_headers_and_skills() -> None:
    """Application resume_parser parses sections, org/date headers, skills, and errors."""
    raw = """
    Projects
    Jobgers Copilot [2025-2026]
    - Built distributed systems and FastAPI services with SQLAlchemy and pytest.

    Education
    IIT Madras:
    - B.Tech in Computer Science and Engineering

    Technical Skills
    Backend | Core
    - Python, PostgreSQL, Redis, Kafka, Docker, Kubernetes, Prometheus
    """
    specs = parse_resume_text(raw)
    assert len(specs) == 3
    assert specs[0].section_type == "project"
    assert specs[0].org_or_title == "Jobgers Copilot"
    assert specs[0].date_range == "2025-2026"
    assert "distributed-systems" in specs[0].skills_tags
    assert "fastapi" in specs[0].skills_tags
    assert specs[1].section_type == "education"
    assert specs[1].org_or_title == "IIT Madras"
    assert specs[2].section_type == "skill"
    assert specs[2].org_or_title == "Backend | Core"

    with pytest.raises(DomainError):
        parse_resume_text("   \n  ")
    with pytest.raises(DomainError):
        parse_resume_text("Experience\n- ok\n")


def test_profile_settings_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Config parses CORS origins, upload limit, and PEER_CLEAR_URLS service names."""
    monkeypatch.setenv("PROFILE_MAX_UPLOAD_MB", "5")
    monkeypatch.setenv(
        "CORS_ALLOWED_ORIGINS",
        "http://127.0.0.1:3000, http://localhost:3000",
    )
    monkeypatch.setenv(
        "PEER_CLEAR_URLS",
        (
            "discovery-service=http://127.0.0.1:8002/internal/events,"
            "http://127.0.0.1:8003/internal/events,"
            "http://127.0.0.1:8004/internal/events,"
            "http://127.0.0.1:8005/internal/events,"
            "http://127.0.0.1:8006/internal/events,"
            "http://127.0.0.1:8007/internal/events,"
            "http://127.0.0.1:9999/custom"
        ),
    )
    settings = ProfileSettings()
    assert settings.max_upload_bytes == 5 * 1024 * 1024
    assert settings.parsed_cors_origins() == ("http://127.0.0.1:3000", "http://localhost:3000")
    assert settings.parsed_peer_targets() == [
        ("discovery-service", "http://127.0.0.1:8002/internal/events"),
        ("pack-service", "http://127.0.0.1:8003/internal/events"),
        ("tracker-service", "http://127.0.0.1:8004/internal/events"),
        ("email-sync-service", "http://127.0.0.1:8005/internal/events"),
        ("notification-service", "http://127.0.0.1:8006/internal/events"),
        ("outreach-service", "http://127.0.0.1:8007/internal/events"),
        ("peer-7", "http://127.0.0.1:9999/custom"),
    ]
