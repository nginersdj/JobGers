"""INT-003 official public ATS JSON API adapters (Greenhouse, Lever, Ashby)."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from time import monotonic
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from jobgers_shared.logging import get_logger

from services.discovery.adapters.sources._common import (
    MAX_DESCRIPTION_LENGTH,
    PerHostRateLimiter,
    SourceAdapterError,
    as_dict,
    as_list,
    as_str,
    clean_html_text,
    fetch_with_backoff,
    matches_preferences,
    normalize_india_location,
    parse_inr_salary_range,
)
from services.discovery.domain.entities import (
    JobSource,
    RawDiscoveredJob,
    SearchPreferences,
    SourceType,
)
from services.discovery.ports.job_source import SourceFetchPermanentError

_logger = get_logger("services.discovery.adapters.sources.ats")

_ATS_DEFAULT_INTERVAL_SECONDS = 1.0
_ATS_DEFAULT_MAX_CONCURRENT = 2


def _parse_url_parts(url: str) -> tuple[str, list[str], dict[str, list[str]]]:
    parsed = urlsplit(url.strip())
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if scheme not in {"http", "https"} or not host:
        raise SourceFetchPermanentError(f"Invalid ATS source URL: {url}")
    segments = [seg for seg in parsed.path.split("/") if seg]
    return host, segments, parse_qs(parsed.query)


class _BaseAtsAdapter(ABC):
    """Shared concurrency, rate-limiting, retry, and PORT-002 flow for public ATS APIs."""

    source_types: frozenset[SourceType]
    _adapter_name: str

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        client: httpx.AsyncClient | None = None,
        rate_limiter: PerHostRateLimiter | None = None,
        semaphore: asyncio.Semaphore | None = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._transport = transport
        self._client = client
        self._sleep_fn = sleep_fn or asyncio.sleep
        self._rate_limiter = rate_limiter or PerHostRateLimiter(
            _ATS_DEFAULT_INTERVAL_SECONDS,
            sleep_fn=self._sleep_fn,
        )
        self._semaphore = semaphore or asyncio.Semaphore(_ATS_DEFAULT_MAX_CONCURRENT)
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries

    @abstractmethod
    def _build_api_url(self, source_url: str) -> str: ...

    @abstractmethod
    def _parse_jobs(
        self,
        payload: Any,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]: ...

    def _resolve_description_api_url(self, url: str) -> str:
        return url

    def _extract_description_from_json(self, payload: Any) -> str:
        data = as_dict(payload)
        for key in ("descriptionPlain", "description", "content", "descriptionHtml"):
            cleaned = clean_html_text(as_str(data.get(key)))
            if cleaned:
                return cleaned
        return ""

    async def _fetch_json(self, api_url: str) -> Any:
        response = await fetch_with_backoff(
            api_url,
            client=self._client,
            transport=self._transport,
            rate_limiter=self._rate_limiter,
            semaphore=self._semaphore,
            timeout_seconds=self._timeout_seconds,
            max_retries=self._max_retries,
            sleep_fn=self._sleep_fn,
        )
        try:
            return response.json()
        except ValueError as exc:
            raise SourceAdapterError(f"Malformed JSON response from {api_url}") from exc

    async def validate(self, source: JobSource) -> bool:
        """Validate that `source` points to a reachable public ATS board."""
        if source.source_type not in self.source_types:
            return False
        try:
            api_url = self._build_api_url(source.source_url)
            await self._fetch_json(api_url)
            return True
        except SourceFetchPermanentError:
            return False

    async def search(
        self,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]:
        """Fetch and normalize jobs from the official public ATS JSON endpoint."""
        started = monotonic()
        api_url = self._build_api_url(source.source_url)
        payload = await self._fetch_json(api_url)
        jobs = self._parse_jobs(payload, source, preferences)
        elapsed_ms = round((monotonic() - started) * 1000)
        _logger.info(
            "ats_search_completed",
            adapter=self._adapter_name,
            source_url=source.source_url,
            elapsed_ms=elapsed_ms,
            item_count=len(jobs),
        )
        return jobs

    async def read_description(self, url: str) -> str:
        """Fetch and return normalized plain-text job description for a public ATS job URL."""
        target_url = self._resolve_description_api_url(url)
        response = await fetch_with_backoff(
            target_url,
            client=self._client,
            transport=self._transport,
            rate_limiter=self._rate_limiter,
            semaphore=self._semaphore,
            timeout_seconds=self._timeout_seconds,
            max_retries=self._max_retries,
            sleep_fn=self._sleep_fn,
        )
        content_type = response.headers.get("content-type", "").lower()
        body_text = response.text
        if "json" in content_type or body_text.lstrip().startswith("{"):
            try:
                extracted = self._extract_description_from_json(response.json())
                if extracted:
                    return extracted
            except ValueError:
                pass
        return clean_html_text(body_text, max_length=MAX_DESCRIPTION_LENGTH) or ""


class GreenhouseApiAdapter(_BaseAtsAdapter):
    """INT-003 adapter for Greenhouse Job Board public JSON API."""

    source_types: frozenset[SourceType] = frozenset({"greenhouse"})
    _adapter_name = "GreenhouseApiAdapter"

    def _extract_board_token(self, source_url: str) -> str:
        host, segments, query = _parse_url_parts(source_url)
        if host in {"boards.greenhouse.io", "job-boards.greenhouse.io"}:
            if len(segments) >= 2 and segments[0] == "embed":
                token = as_str(query.get("for", [""])[0])
                if token:
                    return token
            if segments and segments[0] != "embed":
                return segments[0]
        elif host == "boards-api.greenhouse.io":
            if len(segments) >= 3 and segments[0] == "v1" and segments[1] == "boards":
                return segments[2]
        raise SourceFetchPermanentError(f"Invalid Greenhouse board URL: {source_url}")

    def _build_api_url(self, source_url: str) -> str:
        token = self._extract_board_token(source_url)
        return f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"

    def _resolve_description_api_url(self, url: str) -> str:
        host, segments, _ = _parse_url_parts(url)
        if (
            host in {"boards.greenhouse.io", "job-boards.greenhouse.io"}
            and len(segments) >= 3
            and segments[1] == "jobs"
        ):
            return f"https://boards-api.greenhouse.io/v1/boards/{segments[0]}/jobs/{segments[2]}"
        return url

    def _parse_jobs(
        self,
        payload: Any,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]:
        data = as_dict(payload)
        raw_jobs = as_list(data.get("jobs"))
        results: list[RawDiscoveredJob] = []

        for raw in raw_jobs:
            item = as_dict(raw)
            title = as_str(item.get("title"))[:200]
            job_url = as_str(item.get("absolute_url")) or source.source_url
            if not title or not job_url:
                continue

            loc_obj = as_dict(item.get("location"))
            raw_location = as_str(loc_obj.get("name")) or as_str(item.get("location"))
            location_india = normalize_india_location(raw_location)
            company = as_str(item.get("company_name")) or source.company_name

            if not matches_preferences(title, company, location_india, preferences):
                continue

            description_text = clean_html_text(as_str(item.get("content")))
            salary_min, salary_max = parse_inr_salary_range(description_text)

            results.append(
                RawDiscoveredJob(
                    title=title,
                    company=company[:150],
                    location_india=location_india,
                    job_url=job_url,
                    source_id=source.id,
                    source_type=source.source_type,
                    salary_inr_min=salary_min,
                    salary_inr_max=salary_max,
                    description_text=description_text,
                )
            )
        return results


class LeverApiAdapter(_BaseAtsAdapter):
    """INT-003 adapter for Lever Postings public JSON API."""

    source_types: frozenset[SourceType] = frozenset({"lever"})
    _adapter_name = "LeverApiAdapter"

    def _extract_company_slug(self, source_url: str) -> str:
        host, segments, _ = _parse_url_parts(source_url)
        if host == "jobs.lever.co" and segments:
            return segments[0]
        if (
            host == "api.lever.co"
            and len(segments) >= 3
            and segments[0] == "v0"
            and segments[1] == "postings"
        ):
            return segments[2]
        raise SourceFetchPermanentError(f"Invalid Lever board URL: {source_url}")

    def _build_api_url(self, source_url: str) -> str:
        slug = self._extract_company_slug(source_url)
        return f"https://api.lever.co/v0/postings/{slug}?mode=json"

    def _resolve_description_api_url(self, url: str) -> str:
        host, segments, _ = _parse_url_parts(url)
        if host == "jobs.lever.co" and len(segments) >= 2:
            return f"https://api.lever.co/v0/postings/{segments[0]}/{segments[1]}"
        return url

    def _parse_jobs(
        self,
        payload: Any,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]:
        raw_jobs = as_list(payload)
        results: list[RawDiscoveredJob] = []

        for raw in raw_jobs:
            item = as_dict(raw)
            title = (as_str(item.get("text")) or as_str(item.get("title")))[:200]
            job_url = (
                as_str(item.get("hostedUrl")) or as_str(item.get("applyUrl")) or source.source_url
            )
            if not title or not job_url:
                continue

            categories = as_dict(item.get("categories"))
            raw_location = as_str(categories.get("location"))
            workplace_type = as_str(item.get("workplaceType")).lower()
            if workplace_type == "remote" and "remote" not in raw_location.lower():
                raw_location = f"{raw_location} (Remote)".strip() if raw_location else "Remote"
            location_india = normalize_india_location(raw_location)
            company = source.company_name

            if not matches_preferences(title, company, location_india, preferences):
                continue

            description_plain = as_str(item.get("descriptionPlain"))
            description_text = (
                description_plain[:MAX_DESCRIPTION_LENGTH]
                if description_plain
                else clean_html_text(as_str(item.get("description")))
            )

            salary_range = as_dict(item.get("salaryRange"))
            salary_min, salary_max = parse_inr_salary_range(
                min_value=salary_range.get("min"),
                max_value=salary_range.get("max"),
                currency=as_str(salary_range.get("currency")) or None,
                unit=as_str(salary_range.get("interval")) or None,
            )
            if salary_min is None and salary_max is None:
                salary_min, salary_max = parse_inr_salary_range(description_text)

            results.append(
                RawDiscoveredJob(
                    title=title,
                    company=company[:150],
                    location_india=location_india,
                    job_url=job_url,
                    source_id=source.id,
                    source_type=source.source_type,
                    salary_inr_min=salary_min,
                    salary_inr_max=salary_max,
                    description_text=description_text,
                )
            )
        return results


class AshbyApiAdapter(_BaseAtsAdapter):
    """INT-003 adapter for Ashby public Job Board JSON API."""

    source_types: frozenset[SourceType] = frozenset({"ashby"})
    _adapter_name = "AshbyApiAdapter"

    def _extract_board_slug(self, source_url: str) -> str:
        host, segments, _ = _parse_url_parts(source_url)
        if host == "jobs.ashbyhq.com" and segments:
            return segments[0]
        if (
            host == "api.ashbyhq.com"
            and len(segments) >= 3
            and segments[0] == "posting-api"
            and segments[1] == "job-board"
        ):
            return segments[2]
        raise SourceFetchPermanentError(f"Invalid Ashby board URL: {source_url}")

    def _build_api_url(self, source_url: str) -> str:
        slug = self._extract_board_slug(source_url)
        return f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true"

    def _extract_ashby_salary(
        self,
        item: dict[str, Any],
        description_text: str | None,
    ) -> tuple[int | None, int | None]:
        comp = as_dict(item.get("compensation"))
        for comp_raw in as_list(comp.get("summaryComponents")):
            comp_item = as_dict(comp_raw)
            currency = as_str(comp_item.get("currencyCode"))
            if currency and currency.upper() != "INR":
                continue
            sal_min, sal_max = parse_inr_salary_range(
                min_value=comp_item.get("minValue"),
                max_value=comp_item.get("maxValue"),
                currency=currency or None,
                unit=as_str(comp_item.get("interval")) or None,
            )
            if sal_min is not None or sal_max is not None:
                return (sal_min, sal_max)

        for summary_key in (
            "scrapeableCompensationSalarySummary",
            "compensationTierSummary",
        ):
            sal_min, sal_max = parse_inr_salary_range(as_str(comp.get(summary_key)))
            if sal_min is not None or sal_max is not None:
                return (sal_min, sal_max)

        return parse_inr_salary_range(description_text)

    def _parse_jobs(
        self,
        payload: Any,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]:
        data = as_dict(payload)
        raw_jobs = as_list(data.get("jobs"))
        results: list[RawDiscoveredJob] = []

        for raw in raw_jobs:
            item = as_dict(raw)
            title = as_str(item.get("title"))[:200]
            job_url = (
                as_str(item.get("jobUrl")) or as_str(item.get("applyUrl")) or source.source_url
            )
            if not title or not job_url:
                continue

            raw_location = as_str(item.get("location"))
            is_remote = bool(item.get("isRemote"))
            if is_remote and "remote" not in raw_location.lower():
                if raw_location.lower() in {"", "india"}:
                    raw_location = "Remote (India)"
                else:
                    raw_location = f"{raw_location} (Remote)"
            location_india = normalize_india_location(raw_location)
            company = source.company_name

            if not matches_preferences(title, company, location_india, preferences):
                continue

            description_plain = as_str(item.get("descriptionPlain"))
            description_text = (
                description_plain[:MAX_DESCRIPTION_LENGTH]
                if description_plain
                else clean_html_text(as_str(item.get("descriptionHtml")))
            )
            salary_min, salary_max = self._extract_ashby_salary(item, description_text)

            results.append(
                RawDiscoveredJob(
                    title=title,
                    company=company[:150],
                    location_india=location_india,
                    job_url=job_url,
                    source_id=source.id,
                    source_type=source.source_type,
                    salary_inr_min=salary_min,
                    salary_inr_max=salary_max,
                    description_text=description_text,
                )
            )
        return results
