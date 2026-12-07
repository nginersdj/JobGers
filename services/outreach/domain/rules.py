"""Pure business rules for SVC-007 outreach-service (BR-001, BR-007, FR-010)."""

from __future__ import annotations

import re
from collections.abc import Sequence

from jobgers_shared.errors import DomainError

from services.outreach.domain.entities import (
    MAX_CONTACTS,
    MAX_DRAFT_MESSAGE_LEN,
    MIN_DRAFT_MESSAGE_LEN,
    HiringManagerContact,
    MasterBulletSnapshot,
)

_METRIC_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9.])[₹$€£]?\d+(?:,\d{3})*(?:\.\d+)?(?:%|x|\+|[A-Za-z]{1,4})?(?![A-Za-z0-9%])",
    re.IGNORECASE,
)


def _extract_numeric_tokens(text: str) -> tuple[str, ...]:
    return tuple(m.group(0).replace(",", "").lower() for m in _METRIC_TOKEN_RE.finditer(text))


def cap_public_contacts(
    contacts: Sequence[HiringManagerContact], *, max_contacts: int = MAX_CONTACTS
) -> tuple[HiringManagerContact, ...]:
    """Enforce the maximum public contacts limit (<= 5 per FR-010)."""
    return () if max_contacts <= 0 else tuple(contacts[:max_contacts])


def validate_draft_message(draft_message: str) -> str:
    """Trim and validate outreach draft length against the 10..2000 char contract."""
    cleaned = draft_message.strip()
    if not (MIN_DRAFT_MESSAGE_LEN <= len(cleaned) <= MAX_DRAFT_MESSAGE_LEN):
        msg = f"draft_message must be {MIN_DRAFT_MESSAGE_LEN}..{MAX_DRAFT_MESSAGE_LEN} chars."
        raise DomainError("VALIDATION_ERROR", msg, status_code=422)
    return cleaned


def verify_outreach_truthfulness(
    master_bullets: Sequence[MasterBulletSnapshot],
    draft_message: str,
    cited_bullet_ids: Sequence[str],
) -> tuple[str, ...]:
    """Enforce BR-001: cited bullet IDs and numeric metrics must trace to master bullets."""
    bullet_map = {b.id: b for b in master_bullets}
    if master_bullets and not cited_bullet_ids:
        raise DomainError(
            "BR001_TRUTHFULNESS_VIOLATION",
            "Outreach draft must cite at least one master resume bullet.",
            status_code=422,
        )
    for bid in cited_bullet_ids:
        if bid not in bullet_map:
            raise DomainError(
                "BR001_TRUTHFULNESS_VIOLATION",
                f"Outreach draft cites unknown master bullet ID '{bid}'.",
                status_code=422,
            )

    verified_ids = tuple(dict.fromkeys(cited_bullet_ids))
    sources = [bullet_map[bid] for bid in verified_ids] if verified_ids else list(master_bullets)
    corpus = " ".join(f"{b.org_or_title} {b.content_text}" for b in sources)
    allowed_tokens = set(_extract_numeric_tokens(corpus))
    for token in _extract_numeric_tokens(draft_message):
        if token not in allowed_tokens:
            raise DomainError(
                "BR001_TRUTHFULNESS_VIOLATION",
                f"Numeric/metric token '{token}' in outreach draft is absent from master bullets.",
                status_code=422,
            )
    return verified_ids


def build_fallback_outreach_template(
    *,
    company: str,
    role_title: str,
    contacts: Sequence[HiringManagerContact],
    master_bullets: Sequence[MasterBulletSnapshot],
) -> str:
    """Build a truthful editable template when contacts are empty or LLM fallback triggers."""
    clean_company = company.strip() or "your team"
    clean_role = role_title.strip() or "this role"
    greeting = contacts[0].name.strip() if contacts and contacts[0].name.strip() else "Hiring Team"
    highlights = [b.content_text.strip() for b in master_bullets[:2] if b.content_text.strip()]
    if highlights:
        msg = (
            f"Hi {greeting},\n\n"
            f"I recently applied for the {clean_role} position at {clean_company}. "
            f"My relevant background includes: {' '.join(highlights)}\n\n"
            "I would welcome the chance to connect if my experience aligns with your team."
        )
    else:
        msg = (
            f"Hi {greeting},\n\n"
            f"I recently applied for the {clean_role} position at {clean_company} and wanted to "
            "reach out directly to express my interest.\n\n"
            "I would be glad to share my background and discuss how I can contribute."
        )
    if len(msg) > MAX_DRAFT_MESSAGE_LEN:
        msg = msg[: MAX_DRAFT_MESSAGE_LEN - 3].rstrip() + "..."
    return validate_draft_message(msg)
