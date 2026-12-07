"""Deterministic BR-001 truthfulness verifier (zero LLM-as-judge reliance)."""

from __future__ import annotations

import re
from collections.abc import Sequence

from services.pack.domain.entities import (
    MasterBullet,
    TailoredBullet,
    TruthfulnessAudit,
    TruthfulnessViolation,
)

_METRIC_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9.])[₹$€£]?\d+(?:,\d{3})*(?:\.\d+)?(?:%|x|\+|[A-Za-z]{1,4})?(?![A-Za-z0-9%])",
    re.IGNORECASE,
)


def extract_numeric_tokens(text: str) -> tuple[str, ...]:
    """Extract normalized numeric/metric tokens (e.g. `420ms`, `14M`, `1.2B`, `62%`, `28,000`)."""
    tokens: list[str] = []
    for match in _METRIC_TOKEN_RE.finditer(text):
        normalized = match.group(0).replace(",", "").lower()
        tokens.append(normalized)
    return tuple(tokens)


def _normalize_skill_phrase(value: str) -> str:
    collapsed = re.sub(r"[-_]+", " ", value.strip().lower())
    return re.sub(r"\s+", " ", collapsed).strip()


def _skill_present_in_master(
    skill: str,
    normalized_tags: set[str],
    searchable_texts: Sequence[str],
) -> bool:
    norm = _normalize_skill_phrase(skill)
    if not norm:
        return False
    if norm in normalized_tags:
        return True

    words = norm.split(" ")
    pattern_body = r"[\s\-_]+".join(re.escape(w) for w in words)
    boundary_re = re.compile(
        rf"(?<![A-Za-z0-9+#.]){pattern_body}(?![A-Za-z0-9+#.])",
        re.IGNORECASE,
    )
    return any(boundary_re.search(text) is not None for text in searchable_texts)


def verify_tailored_pack(
    master_bullets: Sequence[MasterBullet],
    tailored_bullets: Sequence[TailoredBullet],
    recommended_skills: Sequence[str],
    cited_cover_letter_bullet_ids: Sequence[str] = (),
) -> TruthfulnessAudit:
    """Verify tailored bullets, numeric metrics, skills, and citations (BR-001)."""
    bullet_map: dict[str, MasterBullet] = {bullet.id: bullet for bullet in master_bullets}
    violations: list[TruthfulnessViolation] = []
    verified_ids: list[str] = []
    seen_verified: set[str] = set()

    if master_bullets and not tailored_bullets:
        violations.append(
            TruthfulnessViolation(
                rule="EMPTY_TAILORED_BULLETS",
                detail="Tailored bullets cannot be empty when master resume has bullets.",
            )
        )

    for tb in tailored_bullets:
        source = bullet_map.get(tb.source_bullet_id)
        if source is None:
            violations.append(
                TruthfulnessViolation(
                    rule="UNMAPPED_BULLET_ID",
                    detail=(
                        f"Tailored bullet references unknown source_bullet_id "
                        f"'{tb.source_bullet_id}'."
                    ),
                    source_bullet_id=tb.source_bullet_id,
                )
            )
            continue

        if tb.source_bullet_id not in seen_verified:
            seen_verified.add(tb.source_bullet_id)
            verified_ids.append(tb.source_bullet_id)

        source_corpus = " ".join(
            part for part in (source.content_text, source.org_or_title, source.date_range) if part
        )
        source_tokens = set(extract_numeric_tokens(source_corpus))
        tailored_tokens = extract_numeric_tokens(tb.tailored_text)
        for token in tailored_tokens:
            if token not in source_tokens:
                violations.append(
                    TruthfulnessViolation(
                        rule="UNMAPPED_METRIC",
                        detail=(
                            f"Numeric/metric token '{token}' in tailored bullet for "
                            f"'{tb.source_bullet_id}' does not exist in source bullet."
                        ),
                        source_bullet_id=tb.source_bullet_id,
                        token=token,
                    )
                )

    for cited_id in cited_cover_letter_bullet_ids:
        if cited_id not in bullet_map:
            violations.append(
                TruthfulnessViolation(
                    rule="UNMAPPED_COVER_LETTER_CITATION",
                    detail=(f"Cover letter cites unknown source_bullet_id '{cited_id}'."),
                    source_bullet_id=cited_id,
                )
            )
        elif cited_id not in seen_verified:
            seen_verified.add(cited_id)
            verified_ids.append(cited_id)

    normalized_tags: set[str] = {
        _normalize_skill_phrase(tag)
        for bullet in master_bullets
        for tag in bullet.skills_tags
        if _normalize_skill_phrase(tag)
    }
    searchable_texts: list[str] = [
        f"{bullet.content_text} {bullet.org_or_title}" for bullet in master_bullets
    ]

    for skill in recommended_skills:
        if not _skill_present_in_master(skill, normalized_tags, searchable_texts):
            violations.append(
                TruthfulnessViolation(
                    rule="UNMAPPED_SKILL",
                    detail=(
                        f"Recommended skill '{skill}' is absent from master resume "
                        "skills_tags and bullet text."
                    ),
                    token=skill,
                )
            )

    return TruthfulnessAudit(
        passed=len(violations) == 0,
        verified_bullet_ids=tuple(verified_ids),
        violations=tuple(violations),
    )
