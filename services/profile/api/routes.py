"""FastAPI routes for SVC-001 profile-service (API-001..API-003, /healthz, /readyz, /metrics)."""

from __future__ import annotations

from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import default as email_default_policy
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Header, Request, Response
from jobgers_shared.errors import DomainError
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

from services.profile.application.use_cases import ProfileService
from services.profile.domain.entities import (
    ExperienceLevel,
    MasterProfile,
    PreferredLocations,
    ProfileUpdateInput,
    ResumeBullet,
    SectionType,
)

SERVICE_NAME = "profile-service"
MULTIPART_FRAMING_ALLOWANCE_BYTES = 64 * 1024

PROFILE_REQUEST_COUNT = Counter(
    "jobgers_profile_requests_total",
    "Total HTTP requests handled by profile-service",
    labelnames=("method", "route", "status_code"),
)
PROFILE_REQUEST_LATENCY = Histogram(
    "jobgers_profile_request_duration_seconds",
    "HTTP request duration in seconds for profile-service",
    labelnames=("method", "route"),
)


class HealthResponse(BaseModel):
    """Health/readiness response schema."""

    status: str
    service: str


class PreferredLocationsDTO(BaseModel):
    """Preferred India cities and remote-India toggle."""

    cities: list[str]
    remote_india: bool = True


class ProfileUpdateDTO(BaseModel):
    """Request schema for API-001 PUT /v1/profile."""

    full_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3)
    phone: str | None = Field(default=None, max_length=20)
    target_titles: list[str] = Field(min_length=1, max_length=10)
    preferred_locations: PreferredLocationsDTO
    experience_level: ExperienceLevel
    min_salary_inr: int | None = Field(default=None, ge=0)
    exclusions: list[str] = Field(default_factory=list, max_length=50)


class MasterProfileDTO(BaseModel):
    """Serialized MasterProfile matching svc-001-profile.yaml."""

    id: str
    full_name: str
    email: str
    phone: str | None
    target_titles: list[str]
    preferred_locations: PreferredLocationsDTO
    experience_level: ExperienceLevel
    min_salary_inr: int | None
    exclusions: list[str]
    source_blob_path: str | None
    updated_at: str


class ResumeBulletDTO(BaseModel):
    """Serialized ResumeBullet matching svc-001-profile.yaml."""

    id: str
    profile_id: str
    section_type: SectionType
    org_or_title: str
    date_range: str | None
    content_text: str
    skills_tags: list[str]
    sort_order: int


class ProfileResponseDTO(BaseModel):
    """Response schema for API-001 GET/PUT /v1/profile."""

    profile: MasterProfileDTO
    bullets: list[ResumeBulletDTO]
    bullet_count: int


class RawResumeTextRequestDTO(BaseModel):
    """JSON request schema for API-002 raw text resume paste."""

    raw_text: str = Field(min_length=1)


class ResumeUploadResponseDTO(BaseModel):
    """Response schema for API-002 POST /v1/profile/resume/upload."""

    bullets: list[ResumeBulletDTO]
    bullet_count: int


class ClearAllRequestDTO(BaseModel):
    """Request schema for API-003 POST /v1/data/clear-all."""

    confirm: bool


class ClearAllResponseDTO(BaseModel):
    """Response schema for API-003 POST /v1/data/clear-all."""

    cleared_services: list[str]
    elapsed_ms: int


def get_profile_service(request: Request) -> ProfileService:
    """Resolve ProfileService from FastAPI application state."""
    return cast(ProfileService, request.app.state.profile_service)


def _to_profile_dto(profile: MasterProfile) -> MasterProfileDTO:
    return MasterProfileDTO(
        id=profile.id,
        full_name=profile.full_name,
        email=profile.email,
        phone=profile.phone,
        target_titles=list(profile.target_titles),
        preferred_locations=PreferredLocationsDTO(
            cities=list(profile.preferred_locations.cities),
            remote_india=profile.preferred_locations.remote_india,
        ),
        experience_level=profile.experience_level,
        min_salary_inr=profile.min_salary_inr,
        exclusions=list(profile.exclusions),
        source_blob_path=profile.source_blob_path,
        updated_at=profile.updated_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def _to_bullet_dto(bullet: ResumeBullet) -> ResumeBulletDTO:
    return ResumeBulletDTO(
        id=bullet.id,
        profile_id=bullet.profile_id,
        section_type=bullet.section_type,
        org_or_title=bullet.org_or_title,
        date_range=bullet.date_range,
        content_text=bullet.content_text,
        skills_tags=list(bullet.skills_tags),
        sort_order=bullet.sort_order,
    )


async def _read_bounded_body(request: Request, max_bytes: int) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared = int(content_length)
        except ValueError as exc:
            raise DomainError(
                "INVALID_RESUME_FILE",
                "Invalid Content-Length header",
                status_code=422,
            ) from exc
        if declared > max_bytes:
            raise DomainError(
                "FILE_TOO_LARGE",
                "Uploaded resume exceeds the 10 MB limit",
                status_code=413,
            )

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise DomainError(
                "FILE_TOO_LARGE",
                "Uploaded resume exceeds the 10 MB limit",
                status_code=413,
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _parse_multipart_file(content_type: str, body: bytes) -> tuple[str | None, bytes]:
    raw_mime = b"Content-Type: " + content_type.encode("latin-1") + b"\r\nMIME-Version: 1.0\r\n\r\n"
    parsed = BytesParser(policy=email_default_policy).parsebytes(raw_mime + body)
    if not parsed.is_multipart():
        raise DomainError(
            "INVALID_RESUME_FILE",
            "Malformed multipart/form-data upload payload",
            status_code=422,
        )

    for part in parsed.iter_parts():
        if not isinstance(part, EmailMessage):
            continue
        field_name = part.get_param("name", header="content-disposition")
        if field_name != "file":
            continue
        payload = part.get_payload(decode=True)
        raw_bytes = payload if isinstance(payload, bytes) else b""
        return part.get_filename(), raw_bytes

    raise DomainError(
        "INVALID_RESUME_FILE",
        "Missing 'file' field in multipart/form-data upload",
        status_code=422,
    )


router = APIRouter()


ProfileServiceDep = Annotated[ProfileService, Depends(get_profile_service)]
IdempotencyKeyHeader = Annotated[str | None, Header(alias="Idempotency-Key")]


@router.get("/healthz", response_model=HealthResponse, tags=["observability"])
async def healthz() -> HealthResponse:
    """Liveness probe."""
    return HealthResponse(status="ok", service=SERVICE_NAME)


@router.get("/readyz", response_model=HealthResponse, tags=["observability"])
async def readyz(service: ProfileServiceDep) -> HealthResponse:
    """Readiness probe verifying SQLite DB-001 responsiveness."""
    ready = await service.check_ready()
    if not ready:
        raise DomainError("STORAGE_ERROR", "Profile datastore is not ready", status_code=503)
    return HealthResponse(status="ready", service=SERVICE_NAME)


@router.get("/metrics", tags=["observability"])
async def metrics() -> Response:
    """Prometheus text metrics endpoint."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@router.get("/v1/profile", response_model=ProfileResponseDTO, tags=["profile"])
async def get_profile(
    service: ProfileServiceDep,
) -> ProfileResponseDTO:
    """API-001 Get MasterProfile and parsed ResumeBullets."""
    profile, bullets = await service.get_profile()
    return ProfileResponseDTO(
        profile=_to_profile_dto(profile),
        bullets=[_to_bullet_dto(b) for b in bullets],
        bullet_count=len(bullets),
    )


@router.put("/v1/profile", response_model=ProfileResponseDTO, tags=["profile"])
async def update_profile(
    payload: ProfileUpdateDTO,
    service: ProfileServiceDep,
) -> ProfileResponseDTO:
    """API-001 Create or update MasterProfile preferences (idempotent)."""
    profile, bullets = await service.upsert_profile(
        ProfileUpdateInput(
            full_name=payload.full_name,
            email=payload.email,
            phone=payload.phone,
            target_titles=tuple(payload.target_titles),
            preferred_locations=PreferredLocations(
                cities=tuple(payload.preferred_locations.cities),
                remote_india=payload.preferred_locations.remote_india,
            ),
            experience_level=payload.experience_level,
            min_salary_inr=payload.min_salary_inr,
            exclusions=tuple(payload.exclusions),
        )
    )
    return ProfileResponseDTO(
        profile=_to_profile_dto(profile),
        bullets=[_to_bullet_dto(b) for b in bullets],
        bullet_count=len(bullets),
    )


@router.post(
    "/v1/profile/resume/upload",
    response_model=ResumeUploadResponseDTO,
    tags=["profile"],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                },
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/RawResumeTextRequestDTO"}
                },
            },
        }
    },
)
async def upload_master_resume(
    request: Request,
    service: ProfileServiceDep,
    idempotency_key: IdempotencyKeyHeader = None,
) -> ResumeUploadResponseDTO:
    """API-002 Upload multipart resume file or JSON raw_text to parse ResumeBullets."""
    content_type = request.headers.get("content-type", "")
    lowered_ct = content_type.lower()
    max_bytes = cast(int, request.app.state.max_upload_bytes)

    if lowered_ct.startswith("multipart/form-data"):
        body = await _read_bounded_body(request, max_bytes + MULTIPART_FRAMING_ALLOWANCE_BYTES)
        filename, file_bytes = _parse_multipart_file(content_type, body)
        bullets = await service.upload_resume(
            file_bytes=file_bytes,
            filename=filename,
            idempotency_key=idempotency_key,
        )
    elif lowered_ct.startswith("application/json"):
        body = await _read_bounded_body(request, max_bytes)
        try:
            dto = RawResumeTextRequestDTO.model_validate_json(body)
        except Exception as exc:
            raise DomainError(
                "INVALID_RESUME_FILE",
                "JSON upload must provide a non-empty 'raw_text' string",
                status_code=422,
            ) from exc
        bullets = await service.upload_resume(
            raw_text=dto.raw_text,
            idempotency_key=idempotency_key,
        )
    else:
        raise DomainError(
            "INVALID_RESUME_FILE",
            "Unsupported Content-Type; send multipart/form-data or application/json",
            status_code=422,
        )

    return ResumeUploadResponseDTO(
        bullets=[_to_bullet_dto(b) for b in bullets],
        bullet_count=len(bullets),
    )


@router.post("/v1/data/clear-all", response_model=ClearAllResponseDTO, tags=["privacy"])
async def clear_all_personal_data(
    payload: ClearAllRequestDTO,
    request: Request,
    service: ProfileServiceDep,
) -> ClearAllResponseDTO:
    """API-003 Wipe all personal data across SVC-001..SVC-007 via EVT-007."""
    correlation_id = getattr(request.state, "correlation_id", None) or request.headers.get(
        "X-Correlation-ID", ""
    )
    result = await service.clear_all_personal_data(
        confirm=payload.confirm,
        correlation_id=str(correlation_id),
    )
    return ClearAllResponseDTO(
        cleared_services=list(result.cleared_services),
        elapsed_ms=result.elapsed_ms,
    )
