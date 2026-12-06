"""Pure text-to-ResumeBullet parsing for SVC-001 master resumes."""

from __future__ import annotations

import re
from typing import Protocol

from jobgers_shared.errors import DomainError

from services.profile.domain.entities import ParsedBulletSpec, SectionType
from services.profile.domain.rules import (
    MAX_BULLET_CONTENT_LEN,
    MAX_DATE_RANGE_LEN,
    MAX_ORG_OR_TITLE_LEN,
    MIN_BULLET_CONTENT_LEN,
)


class ResumeTextExtractor(Protocol):
    """Structural protocol implemented by file-format text extractors."""

    def extract_text(self, filename: str | None, content: bytes) -> str: ...


_SECTION_KEYWORDS: dict[str, SectionType] = {
    "experience": "experience",
    "work experience": "experience",
    "professional experience": "experience",
    "employment": "experience",
    "projects": "project",
    "project": "project",
    "education": "education",
    "skills": "skill",
    "technical skills": "skill",
    "certifications": "cert",
    "certificates": "cert",
}

_DATE_RANGE_RE = re.compile(
    r"(?:\(([^()]{3,60})\)|\[([^\[\]]{3,60})\]|"
    r"\b((?:19|20)\d{2}\s*[-\u2013]\s*(?:(?:19|20)\d{2}|Present|Current))\b)",
    re.IGNORECASE,
)

_BULLET_PREFIX_RE = re.compile(r"^(?:[-*•▪●◦]+|\d+[.)])\s+")

_KNOWN_SKILLS: tuple[str, ...] = (
    "python",
    "fastapi",
    "django",
    "flask",
    "asyncio",
    "pydantic",
    "sqlalchemy",
    "postgresql",
    "sqlite",
    "redis",
    "kafka",
    "docker",
    "kubernetes",
    "aws",
    "gcp",
    "microservices",
    "distributed-systems",
    "distributed systems",
    "api-design",
    "rest",
    "graphql",
    "pytest",
    "prometheus",
    "observability",
    "react",
    "typescript",
    "javascript",
    "java",
    "go",
    "golang",
    "sql",
    "upi",
    "fintech",
    "leadership",
    "mentoring",
    "architecture",
    "reliability",
    "performance",
    "security",
    "idempotency",
    "webhooks",
    "testing",
    "migrations",
    "openpyxl",
    "cross-functional",
    "logging",
    "compliance",
)


def _detect_section_header(line: str) -> SectionType | None:
    normalized = line.strip().strip("#:").strip().lower()
    return _SECTION_KEYWORDS.get(normalized)


def _is_org_or_role_header(line: str) -> bool:
    stripped = line.strip()
    if not stripped or _BULLET_PREFIX_RE.match(stripped):
        return False
    if len(stripped) > 140:
        return False
    if _DATE_RANGE_RE.search(stripped):
        return True
    if stripped.endswith(":") and len(stripped) <= 100:
        return True
    return "|" in stripped and len(stripped.split("|")) <= 3


def _split_org_and_date(header: str) -> tuple[str, str | None]:
    cleaned = header.strip().rstrip(":").strip()
    match = _DATE_RANGE_RE.search(cleaned)
    if not match:
        return cleaned[:MAX_ORG_OR_TITLE_LEN], None
    date_val = next((grp for grp in match.groups() if grp), "").strip()
    org_part = (cleaned[: match.start()] + cleaned[match.end() :]).strip(" -|,\t")
    org_title = (org_part or cleaned)[:MAX_ORG_OR_TITLE_LEN]
    return org_title, (date_val[:MAX_DATE_RANGE_LEN] if date_val else None)


def _extract_skills_tags(text: str) -> tuple[str, ...]:
    lowered = text.lower()
    tags: list[str] = []
    for skill in _KNOWN_SKILLS:
        pattern = rf"(?<![a-z0-9]){re.escape(skill)}(?![a-z0-9])"
        if re.search(pattern, lowered):
            canonical = skill.replace(" ", "-")
            if canonical not in tags:
                tags.append(canonical)
    return tuple(tags)


def parse_resume_text(raw_text: str) -> list[ParsedBulletSpec]:
    """Parse normalized resume text into structured ParsedBulletSpec records."""
    cleaned_text = raw_text.strip()
    if not cleaned_text:
        raise DomainError(
            "INVALID_RESUME_FILE",
            "Resume content is empty or could not be parsed",
            status_code=422,
        )

    current_section: SectionType = "experience"
    current_org = "Uploaded Resume Experience"
    current_date: str | None = None
    specs: list[ParsedBulletSpec] = []

    for raw_line in cleaned_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        detected_section = _detect_section_header(line)
        if detected_section is not None:
            current_section = detected_section
            continue

        if _is_org_or_role_header(line):
            current_org, current_date = _split_org_and_date(line)
            continue

        bullet_text = _BULLET_PREFIX_RE.sub("", line).strip()
        if len(bullet_text) < MIN_BULLET_CONTENT_LEN:
            continue

        content_text = bullet_text[:MAX_BULLET_CONTENT_LEN]
        specs.append(
            ParsedBulletSpec(
                section_type=current_section,
                org_or_title=current_org,
                date_range=current_date,
                content_text=content_text,
                skills_tags=_extract_skills_tags(content_text),
                sort_order=len(specs),
            )
        )

    if not specs:
        raise DomainError(
            "INVALID_RESUME_FILE",
            "No valid resume bullet points found in uploaded resume",
            status_code=422,
        )

    return specs
