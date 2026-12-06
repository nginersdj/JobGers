"""Deterministic 60-day cross-source deduplication rules (BR-002, EC-002)."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from services.discovery.domain.entities import (
    OFFICIAL_ATS_TYPES,
    RawDiscoveredJob,
    SourceType,
)

_TRACKING_QUERY_PARAMS: frozenset[str] = frozenset({"refid", "trk", "trkinfo", "fbclid", "gclid"})

_COMPANY_SUFFIXES: tuple[tuple[str, ...], ...] = (
    ("private", "limited"),
    ("pvt", "ltd"),
    ("limited",),
    ("ltd",),
    ("india",),
    ("inc",),
    ("llc",),
    ("llp",),
    ("corp",),
)

_CITY_ALIASES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bnew delhi\b"), "delhi"),
    (re.compile(r"\bbangalore\b"), "bengaluru"),
    (re.compile(r"\bgurgaon\b"), "gurugram"),
    (re.compile(r"\bbombay\b"), "mumbai"),
    (re.compile(r"\bmadras\b"), "chennai"),
    (re.compile(r"\bcalcutta\b"), "kolkata"),
    (re.compile(r"\bpoona\b"), "pune"),
)

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_WHITESPACE_RE = re.compile(r"\s+")


def _strip_punctuation_and_collapse(value: str) -> str:
    cleaned = _NON_ALNUM_RE.sub(" ", value.lower())
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def canonicalize_url(url: str) -> str:
    """Canonicalize a job URL for exact-link deduplication (BR-002)."""
    parsed = urlsplit(url.strip())
    scheme = parsed.scheme.lower()
    hostname = (parsed.hostname or "").lower()

    try:
        port = parsed.port
    except ValueError:
        port = None

    host_part = f"[{hostname}]" if ":" in hostname else hostname
    is_default_port = (
        port is None or (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    )
    netloc = host_part if is_default_port else f"{host_part}:{port}"

    path = parsed.path or "/"
    if path != "/":
        path = path.rstrip("/") or "/"

    kept_params = [
        (key, val)
        for key, val in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in _TRACKING_QUERY_PARAMS
    ]
    kept_params.sort(key=lambda pair: (pair[0].lower(), pair[0], pair[1]))
    query = urlencode(kept_params, doseq=True)

    return urlunsplit((scheme, netloc, path, query, ""))


def compute_url_hash(url: str) -> str:
    """Compute SHA-256 hex digest of the canonicalized URL."""
    canonical = canonicalize_url(url)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def normalize_company(company: str) -> str:
    """Normalize company name by stripping punctuation and legal/country suffixes."""
    cleaned = _strip_punctuation_and_collapse(company)
    tokens = cleaned.split()
    if not tokens:
        return ""

    changed = True
    while changed and tokens:
        changed = False
        for suffix in _COMPANY_SUFFIXES:
            slen = len(suffix)
            if len(tokens) > slen and tuple(tokens[-slen:]) == suffix:
                tokens = tokens[:-slen]
                changed = True
                break
    return " ".join(tokens)


def normalize_title(title: str) -> str:
    """Normalize role title by lowercasing, removing punctuation, and collapsing whitespace."""
    return _strip_punctuation_and_collapse(title)


def normalize_location(location: str) -> str:
    """Normalize India city aliases and remote India labels (BR-002, NFR-005)."""
    cleaned = _strip_punctuation_and_collapse(location)
    for pattern, replacement in _CITY_ALIASES:
        cleaned = pattern.sub(replacement, cleaned)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def compute_composite_key(company: str, title: str, location_india: str) -> str:
    """Compute normalized `company|title|location` composite dedup key (BR-002)."""
    return "|".join(
        (
            normalize_company(company),
            normalize_title(title),
            normalize_location(location_india),
        )
    )


def is_official_ats(source_type: SourceType | str) -> bool:
    """Return True when `source_type` is an official ATS (`greenhouse`, `lever`, `ashby`)."""
    return source_type in OFFICIAL_ATS_TYPES


def _resolve_source_type(
    job: RawDiscoveredJob,
    source_types_by_id: Mapping[str, SourceType] | None,
) -> SourceType:
    if source_types_by_id is not None and job.source_id is not None:
        resolved = source_types_by_id.get(job.source_id)
        if resolved is not None:
            return resolved
    return job.source_type


def _should_replace(
    existing_job: RawDiscoveredJob,
    existing_type: SourceType,
    candidate_job: RawDiscoveredJob,
    candidate_type: SourceType,
) -> bool:
    candidate_ats = is_official_ats(candidate_type)
    existing_ats = is_official_ats(existing_type)
    if candidate_ats != existing_ats:
        return candidate_ats
    return not existing_job.description_text and bool(candidate_job.description_text)


def deduplicate_batch(
    jobs: Sequence[RawDiscoveredJob],
    existing_url_hashes: AbstractSet[str] = frozenset(),
    existing_composite_keys: AbstractSet[str] = frozenset(),
    source_types_by_id: Mapping[str, SourceType] | None = None,
) -> list[RawDiscoveredJob]:
    """Deduplicate a batch against prior 60-day keys and prefer official ATS on tie (EC-002)."""
    accepted: list[RawDiscoveredJob] = []
    accepted_types: list[SourceType] = []
    index_by_url_hash: dict[str, int] = {}
    index_by_comp_key: dict[str, int] = {}

    for job in jobs:
        url_hash = compute_url_hash(job.job_url)
        comp_key = compute_composite_key(job.company, job.title, job.location_india)
        if url_hash in existing_url_hashes or comp_key in existing_composite_keys:
            continue

        cand_type = _resolve_source_type(job, source_types_by_id)
        existing_idx = index_by_url_hash.get(url_hash)
        if existing_idx is None:
            existing_idx = index_by_comp_key.get(comp_key)

        if existing_idx is None:
            idx = len(accepted)
            accepted.append(job)
            accepted_types.append(cand_type)
            index_by_url_hash[url_hash] = idx
            index_by_comp_key[comp_key] = idx
            continue

        if _should_replace(accepted[existing_idx], accepted_types[existing_idx], job, cand_type):
            accepted[existing_idx] = job
            accepted_types[existing_idx] = cand_type
            index_by_url_hash[url_hash] = existing_idx
            index_by_comp_key[comp_key] = existing_idx

    return accepted
