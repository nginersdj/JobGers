"""Shared HTTP, rate-limiting, retry, and India normalization helpers for PORT-002 adapters."""

from __future__ import annotations

import asyncio
import html
import random
import re
import ssl
from collections.abc import Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from time import monotonic
from typing import Any, cast
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from services.discovery.domain.entities import SearchPreferences
from services.discovery.ports.job_source import SourceFetchPermanentError

USER_AGENT = "Jobgers-Personal/0.1"
MAX_DESCRIPTION_LENGTH = 50_000


def as_dict(value: Any) -> dict[str, Any]:
    """Coerce a mapping value to a plain `dict`, returning `{}` otherwise."""
    if isinstance(value, Mapping):
        return dict(cast(Mapping[str, Any], value))
    return {}


def as_list(value: Any) -> list[Any]:
    """Coerce a list value to a shallow `list`, returning `[]` otherwise."""
    if isinstance(value, list):
        return list(cast(list[Any], value))
    return []


def as_str(value: Any) -> str:
    """Coerce a string value to a stripped `str`, returning `""` otherwise."""
    return value.strip() if isinstance(value, str) else ""


_CITY_CANONICAL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:bangalore|bengaluru|blr)\b", re.IGNORECASE), "Bengaluru"),
    (re.compile(r"\b(?:gurgaon|gurugram)\b", re.IGNORECASE), "Gurugram"),
    (re.compile(r"\b(?:bombay|mumbai)\b", re.IGNORECASE), "Mumbai"),
    (re.compile(r"\b(?:new\s+delhi|delhi\s*ncr|delhi)\b", re.IGNORECASE), "Delhi"),
    (re.compile(r"\b(?:madras|chennai)\b", re.IGNORECASE), "Chennai"),
    (re.compile(r"\b(?:calcutta|kolkata)\b", re.IGNORECASE), "Kolkata"),
    (re.compile(r"\b(?:poona|pune)\b", re.IGNORECASE), "Pune"),
    (re.compile(r"\bhyderabad\b", re.IGNORECASE), "Hyderabad"),
    (re.compile(r"\bnoida\b", re.IGNORECASE), "Noida"),
    (re.compile(r"\bahmedabad\b", re.IGNORECASE), "Ahmedabad"),
    (re.compile(r"\bkochi\b", re.IGNORECASE), "Kochi"),
    (re.compile(r"\bjaipur\b", re.IGNORECASE), "Jaipur"),
    (re.compile(r"\bchandigarh\b", re.IGNORECASE), "Chandigarh"),
    (re.compile(r"\bindore\b", re.IGNORECASE), "Indore"),
)

_REMOTE_RE = re.compile(r"\b(?:remote|work\s+from\s+home|wfh|telecommute)\b", re.IGNORECASE)
_FOREIGN_COUNTRY_RE = re.compile(
    r"\b(?:usa|u\.s\.|united\s+states|canada|uk|united\s+kingdom|europe|emea|apac\s+excl)\b",
    re.IGNORECASE,
)

_NON_INR_CURRENCY_RE = re.compile(
    r"(?:\$|€|£|\b(?:usd|eur|gbp|cad|aud|sgd)\b)",
    re.IGNORECASE,
)
_INR_MARKER_RE = re.compile(
    r"(?:₹|\b(?:inr|rs\.?|rupees?|lpa|lakhs?|lacs?|crores?|cr)\b|\d\s*l\b)",
    re.IGNORECASE,
)
_SALARY_SNIPPET_RE = re.compile(
    r"(?:"
    r"(?:₹|INR|Rs\.?)\s*\d[\d,]*(?:\.\d+)?\s*(?:crores?|cr|lakhs?|lacs?|lpa|l|k)?"
    r"(?:\s*(?:-|\u2013|\u2014|\bto\b)\s*(?:₹|INR|Rs\.?)?\s*\d[\d,]*(?:\.\d+)?\s*(?:crores?|cr|lakhs?|lacs?|lpa|l|k)?)?"
    r"(?:\s*(?:INR|LPA|lacs?\s*PA|lakhs?\s*PA))?"
    r"|"
    r"\d[\d,]*(?:\.\d+)?\s*(?:crores?|cr|lakhs?|lacs?|lpa|l)?\s*(?:-|\u2013|\u2014|\bto\b)\s*"
    r"\d[\d,]*(?:\.\d+)?\s*(?:(?:crores?|cr|lakhs?|lacs?|lpa)\b(?:\s*PA)?|INR\b)"
    r"|"
    r"\d[\d,]*(?:\.\d+)?\s*(?:crores?|cr|lakhs?|lacs?|lpa)\b(?:\s*PA)?"
    r")",
    re.IGNORECASE,
)
_SALARY_NUMBER_RE = re.compile(
    r"(\d+(?:,\d+)*(?:\.\d+)?)\s*(crores?|cr|lakhs?|lacs?|lpa|l|k)?\b",
    re.IGNORECASE,
)
_RANGE_SEP_RE = re.compile(r"(?:-|\u2013|\u2014|\bto\b)", re.IGNORECASE)
_UP_TO_RE = re.compile(r"\b(?:up\s+to|upto|max(?:imum)?)\b", re.IGNORECASE)

_SENIORITY_TOKENS: frozenset[str] = frozenset(
    {"senior", "sr", "staff", "principal", "lead", "junior", "jr", "associate", "i", "ii", "iii"}
)
_WHITESPACE_RE = re.compile(r"\s+")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


class SourceAdapterError(Exception):
    """Retryable/transient source adapter failure (429, 5xx, timeout, quota, network error)."""


def _extract_host(host_or_url: str) -> str:
    if "://" in host_or_url:
        parsed = urlsplit(host_or_url)
        return (parsed.hostname or parsed.netloc or host_or_url).lower()
    return host_or_url.split(":", 1)[0].lower()


class PerHostRateLimiter:
    """Async per-host rate limiter enforcing a minimum interval between requests."""

    def __init__(
        self,
        min_interval_seconds: float,
        clock_fn: Callable[[], float] = monotonic,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._min_interval = max(0.0, float(min_interval_seconds))
        self._clock_fn = clock_fn
        self._sleep_fn = sleep_fn
        self._last_request_by_host: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def wait_for_host(self, host_or_url: str) -> None:
        """Wait if necessary so consecutive requests to the same host respect `min_interval`."""
        if self._min_interval <= 0.0:
            return
        host = _extract_host(host_or_url)
        lock = self._locks.get(host)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[host] = lock

        async with lock:
            last_ts = self._last_request_by_host.get(host)
            if last_ts is not None:
                elapsed = self._clock_fn() - last_ts
                remaining = self._min_interval - elapsed
                if remaining > 0.0:
                    await self._sleep_fn(remaining)
            self._last_request_by_host[host] = self._clock_fn()


def build_tls_context() -> ssl.SSLContext:
    """Build a TLS 1.2+ SSLContext for outbound HTTPS requests (SEC-003)."""
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    stripped = header_value.strip()
    if not stripped:
        return None
    try:
        return max(0.0, float(stripped))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(stripped)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return max(0.0, (dt - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError):
        return None


@asynccontextmanager
async def _acquire_optional_semaphore(semaphore: asyncio.Semaphore | None):
    if semaphore is None:
        yield
        return
    async with semaphore:
        yield


def _compute_backoff_delay(
    attempt: int,
    *,
    base_delay_seconds: float,
    jitterer: Callable[[float, float], float],
    retry_after: float | None = None,
) -> float:
    base = max(0.01, base_delay_seconds) * (2**attempt)
    jitter = max(0.0, jitterer(0.0, 0.25 * base))
    delay = base + jitter
    if retry_after is not None:
        return max(delay, retry_after)
    return delay


async def fetch_with_backoff(
    url: str,
    *,
    client: httpx.AsyncClient | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    rate_limiter: PerHostRateLimiter | None = None,
    semaphore: asyncio.Semaphore | None = None,
    timeout_seconds: float = 30.0,
    max_retries: int = 3,
    base_delay_seconds: float = 0.5,
    sleep_fn: Callable[[float], Awaitable[None]] | None = None,
    jitter_fn: Callable[[float, float], float] | None = None,
    return_on_status: frozenset[int] = frozenset(),
) -> httpx.Response:
    """Fetch `url` with TLS 1.2+, User-Agent, rate limiting, and exponential backoff + jitter."""
    sleeper = sleep_fn or asyncio.sleep
    jitterer = jitter_fn or random.uniform
    total_attempts = 1 + max(0, max_retries)
    request_headers = {"User-Agent": USER_AGENT}

    owns_client = client is None
    active_client = client
    if active_client is None:
        active_client = httpx.AsyncClient(
            transport=transport,
            timeout=timeout_seconds,
            headers=request_headers,
            verify=build_tls_context(),
            follow_redirects=True,
        )

    try:
        last_error_msg = f"Failed to fetch {url}"
        for attempt in range(total_attempts):
            try:
                async with _acquire_optional_semaphore(semaphore):
                    if rate_limiter is not None:
                        await rate_limiter.wait_for_host(url)
                    response = await active_client.get(
                        url,
                        headers=request_headers,
                        timeout=timeout_seconds,
                    )
            except httpx.TransportError as exc:
                last_error_msg = f"Transport error fetching {url}: {type(exc).__name__}"
                if attempt + 1 < total_attempts:
                    delay = _compute_backoff_delay(
                        attempt,
                        base_delay_seconds=base_delay_seconds,
                        jitterer=jitterer,
                    )
                    await sleeper(delay)
                    continue
                raise SourceAdapterError(last_error_msg) from exc
            except httpx.RequestError as exc:
                raise SourceFetchPermanentError(
                    f"Invalid HTTP request for {url}: {type(exc).__name__}"
                ) from exc

            status = response.status_code
            if status in return_on_status or status < 400:
                return response

            if status == 429 or 500 <= status < 600:
                last_error_msg = f"HTTP {status} from {url}"
                if attempt + 1 < total_attempts:
                    retry_after = (
                        _parse_retry_after(response.headers.get("Retry-After"))
                        if status == 429
                        else None
                    )
                    delay = _compute_backoff_delay(
                        attempt,
                        base_delay_seconds=base_delay_seconds,
                        jitterer=jitterer,
                        retry_after=retry_after,
                    )
                    await sleeper(delay)
                    continue
                raise SourceAdapterError(last_error_msg)

            raise SourceFetchPermanentError(f"HTTP {status} permanent failure from {url}")

        raise SourceAdapterError(last_error_msg)
    finally:
        if owns_client:
            await active_client.aclose()


def normalize_india_location(raw: str | None) -> str:
    """Normalize an India job location string to canonical city or `Remote (India)`."""
    if raw is None:
        return "India"
    cleaned = _WHITESPACE_RE.sub(" ", raw).strip()
    if not cleaned:
        return "India"

    matched_cities: list[str] = []
    for pattern, canonical in _CITY_CANONICAL_PATTERNS:
        if pattern.search(cleaned) and canonical not in matched_cities:
            matched_cities.append(canonical)

    is_remote = bool(_REMOTE_RE.search(cleaned))
    if matched_cities:
        city_label = " / ".join(matched_cities)
        if is_remote:
            return f"{city_label} (Remote)"[:120]
        return city_label[:120]

    if is_remote and not _FOREIGN_COUNTRY_RE.search(cleaned):
        return "Remote (India)"

    return cleaned[:120]


def _unit_multiplier(unit_token: str | None, *, default_multiplier: int = 1) -> int:
    if not unit_token:
        return default_multiplier
    lowered = unit_token.lower()
    if lowered in {"cr", "crore", "crores"}:
        return 10_000_000
    if lowered in {"l", "lac", "lacs", "lakh", "lakhs", "lpa"}:
        return 100_000
    if lowered == "k":
        return 1_000
    return default_multiplier


def _coerce_numeric(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        stripped = value.replace(",", "").strip()
        try:
            return float(stripped)
        except ValueError:
            return None
    return None


def parse_inr_salary_range(
    raw: str | int | float | None = None,
    *,
    min_value: str | int | float | None = None,
    max_value: str | int | float | None = None,
    currency: str | None = None,
    unit: str | None = None,
) -> tuple[int | None, int | None]:
    """Parse an INR salary string or structured bounds into annual integer rupees `(min, max)`."""
    if min_value is not None or max_value is not None:
        if currency is not None and currency.strip().upper() not in {"INR", "₹", "RS"}:
            return (None, None)
        period_factor = 12 if unit and "month" in unit.lower() else 1
        parsed_min = _coerce_numeric(min_value)
        parsed_max = _coerce_numeric(max_value)
        int_min = round(parsed_min * period_factor) if parsed_min is not None else None
        int_max = round(parsed_max * period_factor) if parsed_max is not None else None
        if int_min is not None and int_min < 0:
            int_min = None
        if int_max is not None and int_max < 0:
            int_max = None
        if int_min is not None and int_max is not None and int_min > int_max:
            return (int_max, int_min)
        return (int_min, int_max)

    if raw is None:
        return (None, None)

    if isinstance(raw, int | float):
        if currency is not None and currency.strip().upper() not in {"INR", "₹", "RS"}:
            return (None, None)
        val = round(float(raw))
        return (val, None) if val >= 0 else (None, None)

    text = _WHITESPACE_RE.sub(" ", raw).strip()
    if not text:
        return (None, None)

    has_inr_marker = bool(_INR_MARKER_RE.search(text)) or (
        currency is not None and currency.strip().upper() in {"INR", "₹", "RS"}
    )
    if _NON_INR_CURRENCY_RE.search(text) and not has_inr_marker:
        return (None, None)
    if not has_inr_marker:
        return (None, None)

    snippet_match = _SALARY_SNIPPET_RE.search(text)
    snippet = snippet_match.group(0) if snippet_match else text
    matches = list(_SALARY_NUMBER_RE.finditer(snippet))
    if not matches:
        return (None, None)

    trailing_unit = next((m.group(2) for m in reversed(matches) if m.group(2)), None)
    default_mult = _unit_multiplier(trailing_unit, default_multiplier=1)
    if default_mult == 1 and re.search(r"\b(?:lpa|lakhs?|lacs?)\b", snippet, re.IGNORECASE):
        default_mult = 100_000
    elif default_mult == 1 and re.search(r"\b(?:crores?|cr)\b", snippet, re.IGNORECASE):
        default_mult = 10_000_000

    period_factor = (
        12
        if (unit and "month" in unit.lower())
        or re.search(r"(?:/|\bper\s+)(?:month|mo)\b", text, re.IGNORECASE)
        else 1
    )

    values: list[int] = []
    for match in matches[:2]:
        num = float(match.group(1).replace(",", ""))
        mult = _unit_multiplier(match.group(2), default_multiplier=default_mult)
        rupees = round(num * mult * period_factor)
        if rupees > 0:
            values.append(rupees)

    if not values:
        return (None, None)
    if len(values) == 1:
        if _UP_TO_RE.search(text):
            return (None, values[0])
        return (values[0], None)

    first, second = values[0], values[1]
    if _RANGE_SEP_RE.search(snippet[matches[0].end() : matches[1].start()]):
        return (min(first, second), max(first, second))
    return (first, None)


def _title_matches_target(title_lower: str, title_tokens: set[str], target: str) -> bool:
    target_clean = _WHITESPACE_RE.sub(" ", target.lower()).strip()
    if not target_clean:
        return True
    if target_clean in title_lower or title_lower in target_clean:
        return True

    target_tokens = set(_TOKEN_RE.findall(target_clean))
    if not target_tokens:
        return False
    core_tokens = target_tokens - _SENIORITY_TOKENS
    if core_tokens and len(core_tokens) >= 2 and core_tokens.issubset(title_tokens):
        return True
    return target_tokens.issubset(title_tokens)


def matches_preferences(
    title: str,
    company: str,
    location: str,
    preferences: SearchPreferences,
) -> bool:
    """Return True if a job satisfies exclusions, target titles, and India location preferences."""
    title_lower = title.lower()
    company_lower = company.lower()
    raw_loc_lower = location.lower()
    norm_loc_lower = normalize_india_location(location).lower()
    haystack = f"{title_lower} {company_lower} {raw_loc_lower} {norm_loc_lower}"

    for exclusion in preferences.exclusions:
        term = exclusion.strip().lower()
        if term and term in haystack:
            return False

    if preferences.target_titles:
        title_tokens = set(_TOKEN_RE.findall(title_lower))
        if not any(
            _title_matches_target(title_lower, title_tokens, target)
            for target in preferences.target_titles
        ):
            return False

    if preferences.cities:
        city_hit = any(
            normalize_india_location(city).lower() in norm_loc_lower
            or city.strip().lower() in raw_loc_lower
            for city in preferences.cities
            if city.strip()
        )
        remote_hit = (
            preferences.remote_india
            and "remote" in norm_loc_lower
            and not _FOREIGN_COUNTRY_RE.search(raw_loc_lower)
        )
        if not city_hit and not remote_hit:
            return False

    return True


def clean_html_text(
    raw_html: str | None,
    *,
    max_length: int = MAX_DESCRIPTION_LENGTH,
) -> str | None:
    """Strip HTML tags and decode entities into clean normalized text."""
    if not raw_html:
        return None
    unescaped = html.unescape(raw_html)
    soup = BeautifulSoup(unescaped, "html.parser")
    text = _WHITESPACE_RE.sub(" ", soup.get_text(" ", strip=True)).strip()
    if not text:
        return None
    return text[:max_length]
