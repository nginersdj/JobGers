"""Rules-first email status classifier enforcing BR-006 & EC-003 (0% false auto-update)."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from services.email_sync.domain.entities import (
    DEFAULT_CONFIDENCE_THRESHOLD,
    MAX_SNIPPET_LENGTH,
    VALID_DETECTED_STATUSES,
    ClassificationDecision,
    DetectedStatus,
    TrackedApplicationCandidate,
    truncate_snippet,
)

_LEGAL_SUFFIX_RE = re.compile(
    r"\b(?:pvt\.?\s*ltd\.?|private\s+limited|limited|ltd\.?|inc\.?|llc|corp\.?|llp)\b",
    re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

_NEGATED_OFFER_RE = re.compile(
    r"\b(?:cannot|unable\s+to|not\s+able\s+to|no)\s+(?:extend\s+an?\s+)?offer\b",
    re.IGNORECASE,
)
_OFFER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\boffer\s+letter\b", re.IGNORECASE),
    re.compile(r"\bformal\s+(?:job\s+)?offer\b", re.IGNORECASE),
    re.compile(r"\bdelighted\s+to\s+extend\b.*\boffer\b", re.IGNORECASE),
    re.compile(r"\bpleased\s+to\s+(?:extend|offer)\b", re.IGNORECASE),
    re.compile(r"\bjob\s+offer\b", re.IGNORECASE),
    re.compile(r"\bextend(?:ing)?\s+an?\s+offer\b", re.IGNORECASE),
    re.compile(r"\bcompensation\s+package\b", re.IGNORECASE),
)
_REJECTED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bunfortunately\b", re.IGNORECASE),
    re.compile(r"\bnot\s+(?:be\s+)?(?:moving|proceeding)\s+forward\b", re.IGNORECASE),
    re.compile(r"\bdecided\s+not\s+to\s+(?:move|proceed)\b", re.IGNORECASE),
    re.compile(r"\bother\s+candidates\b", re.IGNORECASE),
    re.compile(r"\bposition\s+has\s+been\s+filled\b", re.IGNORECASE),
    re.compile(r"\bregret\s+to\s+inform\b", re.IGNORECASE),
    re.compile(r"\bnot\s+selected\b", re.IGNORECASE),
    re.compile(r"\bapplication\s+(?:was\s+)?unsuccessful\b", re.IGNORECASE),
)
_INTERVIEW_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\binterview\s+invitation\b", re.IGNORECASE),
    re.compile(
        r"\binvite\s+you\s+to\s+(?:schedule\s+)?(?:an?\s+|your\s+)?"
        r"(?:technical|phone|video|onsite|final|hr|hiring\s+manager)?\s*interview\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bschedule\s+(?:your\s+|an?\s+)?"
        r"(?:technical|phone|video|onsite|final|hr|hiring\s+manager)?\s*interview\b",
        re.IGNORECASE,
    ),
    re.compile(r"\binterview\s+round\b", re.IGNORECASE),
    re.compile(r"\btechnical\s+round\b", re.IGNORECASE),
    re.compile(r"\bcoding\s+(?:assessment|challenge)\b", re.IGNORECASE),
    re.compile(r"\binterview\b", re.IGNORECASE),
)
_UNDER_REVIEW_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bcurrently\s+reviewing\b", re.IGNORECASE),
    re.compile(r"\bunder\s+review\b", re.IGNORECASE),
    re.compile(r"\breviewing\s+your\s+(?:profile|application)\b", re.IGNORECASE),
    re.compile(r"\bapplication\s+(?:has\s+been\s+)?received\b", re.IGNORECASE),
    re.compile(r"\bshortlisted\b", re.IGNORECASE),
    re.compile(r"\bnext\s+steps\b", re.IGNORECASE),
    re.compile(r"\bthank\s+you\s+for\s+applying\b", re.IGNORECASE),
)

_PROMO_MARKERS_RE = re.compile(
    r"\b(?:unsubscribe|promotional\s+coupon|discount|weekly\s+top|newsletter|"
    r"deals?\s+this\s+week|claim\s+your|promo\s+code|black\s+friday|flash\s+sale)\b",
    re.IGNORECASE,
)

_STOP_WORDS: frozenset[str] = frozenset({"the", "and", "for", "with", "of", "at", "in", "a", "an"})


@dataclass(frozen=True, slots=True)
class LlmClassificationHint:
    """Optional structured hint returned by `PORT-001` email classification callback."""

    detected_status: DetectedStatus | None
    confidence_score: float
    matched_application_id: str | None = None


EmailLlmClassifierCallback = Callable[
    [str, str, str, Sequence[TrackedApplicationCandidate]],
    LlmClassificationHint | None,
]


def _normalize_text(value: str) -> str:
    lowered = _NON_ALNUM_RE.sub(" ", value.lower())
    return " ".join(lowered.split())


def _company_variants(company: str) -> tuple[str, ...]:
    base = _normalize_text(company)
    stripped = _normalize_text(_LEGAL_SUFFIX_RE.sub(" ", company))
    variants: list[str] = []
    for candidate in (base, stripped):
        if candidate and candidate not in variants:
            variants.append(candidate)
    compact = stripped.replace(" ", "")
    if len(compact) >= 4 and compact not in variants:
        variants.append(compact)
    return tuple(variants)


def _contains_phrase(haystack_norm: str, phrase_norm: str) -> bool:
    if not phrase_norm:
        return False
    pattern = re.compile(rf"(?:^|\s){re.escape(phrase_norm)}(?:$|\s)")
    return pattern.search(haystack_norm) is not None


def _matches_company(
    company: str,
    sender_norm: str,
    subject_norm: str,
    snippet_norm: str,
) -> bool:
    for variant in _company_variants(company):
        if len(variant) <= 2:
            continue
        if (
            _contains_phrase(subject_norm, variant)
            or _contains_phrase(snippet_norm, variant)
            or _contains_phrase(sender_norm, variant)
        ):
            return True
    return False


def _role_match_score(role_title: str, subject_norm: str, snippet_norm: str) -> float:
    role_norm = _normalize_text(role_title)
    if not role_norm:
        return 0.0
    combined_norm = f"{subject_norm} {snippet_norm}".strip()
    if _contains_phrase(subject_norm, role_norm) or _contains_phrase(snippet_norm, role_norm):
        return 1.0

    tokens = [tok for tok in role_norm.split() if tok not in _STOP_WORDS and len(tok) >= 2]
    if not tokens:
        return 0.0
    matched_tokens = sum(1 for tok in tokens if _contains_phrase(combined_norm, tok))
    ratio = matched_tokens / len(tokens)
    if len(tokens) >= 2 and matched_tokens >= 2 and ratio >= 0.75:
        return 0.85
    if ratio >= 0.5 and matched_tokens >= 1:
        return 0.5
    return 0.0


def _detect_status(subject: str, snippet: str) -> tuple[DetectedStatus | None, float]:
    combined = f"{subject}\n{snippet}"
    if not _NEGATED_OFFER_RE.search(combined) and any(p.search(combined) for p in _OFFER_PATTERNS):
        return "Offer", 0.96
    if any(p.search(combined) for p in _REJECTED_PATTERNS):
        return "Rejected", 0.94
    if any(p.search(combined) for p in _INTERVIEW_PATTERNS):
        return "Interview", 0.95
    if any(p.search(combined) for p in _UNDER_REVIEW_PATTERNS):
        return "UnderReview", 0.88
    return None, 0.0


def apply_br006_classification_gate(
    *,
    company_candidates: Sequence[TrackedApplicationCandidate],
    detected_status: DetectedStatus | None,
    confidence_score: float,
    disambiguated_candidate_id: str | None = None,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> ClassificationDecision:
    """Enforce `BR-006` / `EC-003` final gating: zero false auto-updates."""
    if not company_candidates:
        return ClassificationDecision(
            match_status="Ignored",
            detected_status=None,
            confidence_score=0.0,
            matched_application_id=None,
            candidate_company=None,
            candidate_app_ids=(),
        )

    candidate_company = company_candidates[0].company
    all_candidate_ids = tuple(c.id for c in company_candidates)
    clamped_confidence = max(0.0, min(1.0, confidence_score))

    if disambiguated_candidate_id is not None and disambiguated_candidate_id in all_candidate_ids:
        effective_ids = (disambiguated_candidate_id,)
    else:
        effective_ids = all_candidate_ids

    if (
        detected_status is not None
        and detected_status in VALID_DETECTED_STATUSES
        and clamped_confidence >= confidence_threshold
        and len(effective_ids) == 1
    ):
        return ClassificationDecision(
            match_status="AutoMatched",
            detected_status=detected_status,
            confidence_score=round(clamped_confidence, 4),
            matched_application_id=effective_ids[0],
            candidate_company=candidate_company,
            candidate_app_ids=effective_ids,
        )

    return ClassificationDecision(
        match_status="NeedsReview",
        detected_status=detected_status if detected_status in VALID_DETECTED_STATUSES else None,
        confidence_score=round(clamped_confidence, 4),
        matched_application_id=None,
        candidate_company=candidate_company,
        candidate_app_ids=all_candidate_ids,
    )


def classify_email_message(
    *,
    sender: str,
    subject: str,
    snippet: str,
    candidates: Sequence[TrackedApplicationCandidate],
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    llm_classifier: EmailLlmClassifierCallback | None = None,
    llm_hint: LlmClassificationHint | None = None,
) -> ClassificationDecision:
    """Classify a minimized email header+snippet against active tracked applications.

    Enforces `BR-006` & `EC-003` strictly:
    - Unrelated / promotional emails matching zero tracked companies -> `Ignored`.
    - `AutoMatched` ONLY when `confidence >= confidence_threshold` AND `candidate_count == 1`
      (or exact unambiguous single-role disambiguation) AND `detected_status is not None`.
    - Multi-role same-company emails without unambiguous role match or low-confidence matches for
      a tracked company -> ALWAYS `NeedsReview`.
    """
    safe_snippet = truncate_snippet(snippet, MAX_SNIPPET_LENGTH)
    sender_norm = _normalize_text(sender)
    subject_norm = _normalize_text(subject)
    snippet_norm = _normalize_text(safe_snippet)

    company_candidates = [
        candidate
        for candidate in candidates
        if _matches_company(candidate.company, sender_norm, subject_norm, snippet_norm)
    ]

    if not company_candidates:
        return ClassificationDecision(
            match_status="Ignored",
            detected_status=None,
            confidence_score=0.0,
            matched_application_id=None,
            candidate_company=None,
            candidate_app_ids=(),
        )

    detected_status, status_confidence = _detect_status(subject, safe_snippet)

    # Pure marketing blasts mentioning a tracked company without recruiting intent stay Ignored.
    if detected_status is None and _PROMO_MARKERS_RE.search(f"{subject}\n{safe_snippet}"):
        return ClassificationDecision(
            match_status="Ignored",
            detected_status=None,
            confidence_score=0.0,
            matched_application_id=None,
            candidate_company=None,
            candidate_app_ids=(),
        )

    exact_role_matches = [
        candidate
        for candidate in company_candidates
        if _role_match_score(candidate.role_title, subject_norm, snippet_norm) == 1.0
    ]
    strong_role_matches = [
        candidate
        for candidate in company_candidates
        if _role_match_score(candidate.role_title, subject_norm, snippet_norm) >= 0.85
    ]

    disambiguated_id: str | None = None
    role_confidence = 0.0

    if len(company_candidates) == 1:
        only_candidate = company_candidates[0]
        disambiguated_id = only_candidate.id
        role_score = _role_match_score(only_candidate.role_title, subject_norm, snippet_norm)
        role_confidence = 0.95 if role_score >= 0.85 else 0.70
    elif len(exact_role_matches) == 1:
        disambiguated_id = exact_role_matches[0].id
        role_confidence = 0.95
    elif len(strong_role_matches) == 1:
        disambiguated_id = strong_role_matches[0].id
        role_confidence = 0.88
    else:
        # >= 2 candidates at the same company with no unambiguous role name -> EC-003 NeedsReview
        disambiguated_id = None
        role_confidence = 0.45

    combined_confidence = (
        min(status_confidence, role_confidence) if detected_status is not None else 0.35
    )

    # Optional PORT-001 LLM classifier callback when rules are uncertain on a single candidate.
    hint = llm_hint
    if (
        hint is None
        and llm_classifier is not None
        and (combined_confidence < confidence_threshold or detected_status is None)
    ):
        hint = llm_classifier(sender, subject, safe_snippet, company_candidates)

    if hint is not None:
        if hint.detected_status in VALID_DETECTED_STATUSES and detected_status is None:
            detected_status = hint.detected_status
        # Never allow an LLM hint to override multi-role same-company ambiguity (BR-006/EC-003).
        if len(company_candidates) == 1 or disambiguated_id is not None:
            combined_confidence = max(combined_confidence, hint.confidence_score)

    return apply_br006_classification_gate(
        company_candidates=company_candidates,
        detected_status=detected_status,
        confidence_score=combined_confidence,
        disambiguated_candidate_id=disambiguated_id,
        confidence_threshold=confidence_threshold,
    )
