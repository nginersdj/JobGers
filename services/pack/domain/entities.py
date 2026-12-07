"""Pure domain entities, LaTeX escaping (SEC-007), and value objects for SVC-003."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

PackStatus = Literal["Drafting", "Ready", "Edited", "Exported", "Failed"]

VALID_PACK_STATUSES: frozenset[str] = frozenset(
    {"Drafting", "Ready", "Edited", "Exported", "Failed"}
)

EVENT_JOB_APPROVED = "discovery.job_approved.v1"
EVENT_DATA_CLEAR_REQUESTED = "workspace.data_clear_requested.v1"

MAX_GUIDANCE_LENGTH = 300

_LATEX_ESCAPE_MAP: dict[str, str] = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "&": r"\&",
    "#": r"\#",
    "_": r"\_",
    "%": r"\%",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def normalize_utc(dt: datetime) -> datetime:
    """Return a timezone-aware UTC datetime."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def escape_latex(text: str) -> str:
    """Escape LaTeX special characters in a single pass to prevent TeX injection (SEC-007)."""
    return "".join(_LATEX_ESCAPE_MAP.get(ch, ch) for ch in text)


@dataclass(frozen=True, slots=True)
class MasterBullet:
    """Single factual career bullet fetched from SVC-001 (API-001)."""

    id: str
    profile_id: str
    section_type: str
    org_or_title: str
    date_range: str | None
    content_text: str
    skills_tags: tuple[str, ...] = ()
    sort_order: int = 0


@dataclass(frozen=True, slots=True)
class MasterProfileSnapshot:
    """Candidate master profile and bullets fetched from SVC-001 (API-001)."""

    id: str
    full_name: str
    email: str
    phone: str | None = None
    target_titles: tuple[str, ...] = ()
    experience_level: str = "Senior"
    bullets: tuple[MasterBullet, ...] = ()


@dataclass(frozen=True, slots=True)
class JobListingSnapshot:
    """Approved job listing snapshot fetched from SVC-002 (API-006)."""

    id: str
    title: str
    company: str
    location_india: str
    job_url: str
    description_text: str | None = None
    status: str = "Approved"


@dataclass(frozen=True, slots=True)
class TailoredBullet:
    """Single tailored resume bullet mapped to an authoritative `MasterBullet`."""

    source_bullet_id: str
    tailored_text: str
    section_type: str = "experience"
    org_or_title: str = ""
    date_range: str | None = None


@dataclass(frozen=True, slots=True)
class ApplicationPack:
    """Versioned tailored Application Pack owned by SVC-003 (DB-003)."""

    id: str
    job_listing_id: str
    version_num: int
    status: PackStatus
    selected_bullet_ids: tuple[str, ...]
    resume_tex_source: str
    cover_letter_text: str
    recommended_skills: tuple[str, ...]
    guidance_prompt: str | None
    pdf_blob_path: str | None
    llm_provider_used: str
    token_cost_usd: float
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PackVersion:
    """Immutable snapshot of a single version of an `ApplicationPack`."""

    pack_id: str
    job_listing_id: str
    version_num: int
    status: PackStatus
    selected_bullet_ids: tuple[str, ...]
    resume_tex_source: str
    cover_letter_text: str
    recommended_skills: tuple[str, ...]
    guidance_prompt: str | None
    pdf_blob_path: str | None
    llm_provider_used: str
    token_cost_usd: float
    created_at: datetime

    @classmethod
    def from_pack(cls, pack: ApplicationPack) -> PackVersion:
        """Create a `PackVersion` snapshot from an `ApplicationPack`."""
        return cls(
            pack_id=pack.id,
            job_listing_id=pack.job_listing_id,
            version_num=pack.version_num,
            status=pack.status,
            selected_bullet_ids=pack.selected_bullet_ids,
            resume_tex_source=pack.resume_tex_source,
            cover_letter_text=pack.cover_letter_text,
            recommended_skills=pack.recommended_skills,
            guidance_prompt=pack.guidance_prompt,
            pdf_blob_path=pack.pdf_blob_path,
            llm_provider_used=pack.llm_provider_used,
            token_cost_usd=pack.token_cost_usd,
            created_at=pack.created_at,
        )


@dataclass(frozen=True, slots=True)
class AiUsageRecord:
    """Per-call LLM token and USD spend record persisted in DB-003 (`DEC-027`)."""

    id: str
    pack_id: str | None
    task: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    recorded_at: datetime


@dataclass(frozen=True, slots=True)
class TruthfulnessViolation:
    """Single deterministic BR-001 truthfulness check violation."""

    rule: str
    detail: str
    source_bullet_id: str | None = None
    token: str | None = None


@dataclass(frozen=True, slots=True)
class TruthfulnessAudit:
    """Result of deterministic BR-001 verification against `MasterBullet`s."""

    passed: bool
    verified_bullet_ids: tuple[str, ...] = ()
    violations: tuple[TruthfulnessViolation, ...] = ()


@dataclass(frozen=True, slots=True)
class PdfExportResult:
    """Compiled PDF output and updated `ApplicationPack` metadata (`FR-006.AC2`)."""

    pack: ApplicationPack
    pdf_bytes: bytes
    filename: str
    blob_path: str


def render_plain_tex_resume(
    profile: MasterProfileSnapshot,
    job: JobListingSnapshot,
    tailored_bullets: Sequence[TailoredBullet],
    recommended_skills: Sequence[str],
) -> str:
    """Render a SEC-007-escaped plain LaTeX resume document."""
    name_tex = escape_latex(profile.full_name)
    email_tex = escape_latex(profile.email)
    role_tex = escape_latex(job.title)
    company_tex = escape_latex(job.company)

    lines: list[str] = [
        r"\documentclass[11pt,a4paper]{article}",
        r"\usepackage[margin=0.7in]{geometry}",
        r"\usepackage[hidelinks]{hyperref}",
        r"\begin{document}",
        rf"\section*{{{name_tex}}}",
        rf"\noindent {email_tex} \\",
        rf"\textit{{Tailored for {role_tex} at {company_tex}}}",
        "",
        r"\subsection*{Experience \& Highlights}",
        r"\begin{itemize}",
    ]

    for bullet in tailored_bullets:
        org = escape_latex(bullet.org_or_title) if bullet.org_or_title else ""
        date = escape_latex(bullet.date_range) if bullet.date_range else ""
        text = escape_latex(bullet.tailored_text)
        prefix = f"\\textbf{{{org}}}" if org else ""
        if prefix and date:
            prefix = f"{prefix} ({date}): "
        elif prefix:
            prefix = f"{prefix}: "
        lines.append(f"  \\item {prefix}{text}")

    lines.append(r"\end{itemize}")

    if recommended_skills:
        skills_tex = ", ".join(escape_latex(skill) for skill in recommended_skills)
        lines.extend(
            [
                "",
                r"\subsection*{Skills}",
                rf"\noindent {skills_tex}",
            ]
        )

    lines.extend(["", r"\end{document}", ""])
    return "\n".join(lines)
