"""INT-004 polite robots.txt-respecting career page HTML / Schema.org JSON-LD adapter."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from time import monotonic
from typing import Any, cast
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup, Tag
from jobgers_shared.logging import get_logger

from services.discovery.adapters.sources._common import (
    MAX_DESCRIPTION_LENGTH,
    USER_AGENT,
    PerHostRateLimiter,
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

_logger = get_logger("services.discovery.adapters.sources.career_page")

_CAREER_DEFAULT_INTERVAL_SECONDS = 2.0

_CAPTCHA_INDICATORS: tuple[str, ...] = (
    "g-recaptcha",
    "h-captcha",
    "cf-turnstile",
    "recaptcha/api.js",
    "hcaptcha.com/1/api.js",
    "challenges.cloudflare.com",
    "verify you are human",
)
_LOGIN_PATH_RE = re.compile(r"/(?:login|signin|sign-in|auth)(?:/|$)", re.IGNORECASE)
_JOB_CONTAINER_RE = re.compile(r"(?:job|opening|position|career|role|listing)", re.IGNORECASE)
_JOB_HREF_RE = re.compile(
    r"/(?:jobs?|careers|positions?|openings?|roles?|vacancies)(?:/|[?#]|$)",
    re.IGNORECASE,
)
_IGNORED_HREF_RE = re.compile(
    r"^(?:#|javascript:|mailto:|tel:)|/(?:login|signin|sign-in|signup|register|privacy|terms|cookies?|about|contact)(?:/|$)",
    re.IGNORECASE,
)


def _tag_attr_str(tag: Tag, attr_name: str) -> str:
    raw = tag.get(attr_name)
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, list):
        return " ".join(str(part) for part in raw).strip()
    return ""


def _validate_http_url(url: str) -> tuple[str, str]:
    parsed = urlsplit(url.strip())
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
        raise SourceFetchPermanentError(f"Invalid career page URL: {url}")
    return scheme, parsed.netloc


def _is_job_posting_type(type_value: Any) -> bool:
    if isinstance(type_value, str):
        return type_value.strip().lower() in {"jobposting", "schema:jobposting"}
    if isinstance(type_value, list):
        return any(
            isinstance(item, str) and item.strip().lower() in {"jobposting", "schema:jobposting"}
            for item in cast(list[Any], type_value)
        )
    return False


def _collect_job_posting_dicts(node: Any, out: list[dict[str, Any]]) -> None:
    if isinstance(node, list):
        for elem in cast(list[Any], node):
            _collect_job_posting_dicts(elem, out)
        return

    if not isinstance(node, dict):
        return

    obj = dict(cast(dict[str, Any], node))
    if _is_job_posting_type(obj.get("@type")):
        out.append(obj)
        return

    if "@graph" in obj:
        _collect_job_posting_dicts(obj["@graph"], out)
    if "itemListElement" in obj:
        for item in as_list(obj["itemListElement"]):
            item_dict = as_dict(item)
            if "item" in item_dict:
                _collect_job_posting_dicts(item_dict["item"], out)
            else:
                _collect_job_posting_dicts(item, out)


def _extract_jsonld_job_postings(soup: BeautifulSoup) -> list[dict[str, Any]]:
    postings: list[dict[str, Any]] = []
    ld_json_re = re.compile(r"application/ld\+json", re.I)
    for script in soup.find_all("script", attrs={"type": ld_json_re}):
        raw_text = script.string or script.get_text()
        if not raw_text or not raw_text.strip():
            continue
        try:
            parsed = json.loads(raw_text)
        except ValueError:
            continue
        _collect_job_posting_dicts(parsed, postings)
    return postings


def _has_login_or_captcha_wall(html_text: str, soup: BeautifulSoup, final_url: str) -> bool:
    lowered = html_text.lower()
    if any(indicator in lowered for indicator in _CAPTCHA_INDICATORS):
        return True
    if soup.find("input", attrs={"type": re.compile(r"^password$", re.I)}) is not None:
        return True
    parsed_final = urlsplit(final_url)
    return bool(_LOGIN_PATH_RE.search(parsed_final.path))


def _extract_jsonld_location(posting: dict[str, Any]) -> str:
    raw_loc = posting.get("jobLocation")
    loc_items = as_list(raw_loc) if isinstance(raw_loc, list) else ([raw_loc] if raw_loc else [])
    loc_parts: list[str] = []
    for loc_entry in loc_items:
        loc_dict = as_dict(loc_entry)
        if not loc_dict and isinstance(loc_entry, str):
            loc_parts.append(loc_entry.strip())
            continue
        addr = as_dict(loc_dict.get("address"))
        if addr:
            locality = as_str(addr.get("addressLocality"))
            region = as_str(addr.get("addressRegion"))
            country = as_str(addr.get("addressCountry"))
            combined = ", ".join(part for part in (locality, region, country) if part)
            if combined:
                loc_parts.append(combined)
                continue
        name = as_str(loc_dict.get("name"))
        if name:
            loc_parts.append(name)

    loc_type = as_str(posting.get("jobLocationType")).upper()
    is_telecommute = loc_type == "TELECOMMUTE"
    raw_loc_text = ", ".join(part for part in loc_parts if part)

    if is_telecommute:
        if raw_loc_text:
            return normalize_india_location(f"{raw_loc_text} (Remote)")
        req = posting.get("applicantLocationRequirements")
        req_items = as_list(req) if isinstance(req, list) else ([req] if req else [])
        req_names = [as_str(as_dict(item).get("name")) or as_str(item) for item in req_items]
        if any("india" in name.lower() for name in req_names if name) or not req_names:
            return "Remote (India)"
        return normalize_india_location(f"Remote ({', '.join(n for n in req_names if n)})")

    return normalize_india_location(raw_loc_text)


def _extract_jsonld_salary(
    posting: dict[str, Any],
    description_text: str | None,
) -> tuple[int | None, int | None]:
    base_salary = posting.get("baseSalary")
    if isinstance(base_salary, str):
        return parse_inr_salary_range(base_salary)
    salary_dict = as_dict(base_salary)
    if salary_dict:
        currency = as_str(salary_dict.get("currency")) or None
        val_raw = salary_dict.get("value")
        val_dict = as_dict(val_raw)
        if val_dict:
            min_v = val_dict.get("minValue")
            max_v = val_dict.get("maxValue")
            single_v = val_dict.get("value")
            unit = as_str(val_dict.get("unitText")) or None
            if min_v is not None or max_v is not None:
                sal_min, sal_max = parse_inr_salary_range(
                    min_value=min_v,
                    max_value=max_v,
                    currency=currency,
                    unit=unit,
                )
                if sal_min is not None or sal_max is not None:
                    return (sal_min, sal_max)
            elif single_v is not None:
                sal_min, sal_max = parse_inr_salary_range(
                    min_value=single_v,
                    currency=currency,
                    unit=unit,
                )
                if sal_min is not None or sal_max is not None:
                    return (sal_min, sal_max)
        elif val_raw is not None:
            sal_min, sal_max = parse_inr_salary_range(
                min_value=val_raw if isinstance(val_raw, int | float) else None,
                raw=val_raw if isinstance(val_raw, str) else None,
                currency=currency,
            )
            if sal_min is not None or sal_max is not None:
                return (sal_min, sal_max)
    return parse_inr_salary_range(description_text)


class CareerPageHtmlAdapter:
    """INT-004 polite HTML / Schema.org JobPosting adapter for custom company career pages."""

    source_types: frozenset[SourceType] = frozenset({"career_page"})

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        client: httpx.AsyncClient | None = None,
        rate_limiter: PerHostRateLimiter | None = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._transport = transport
        self._client = client
        self._sleep_fn = sleep_fn or asyncio.sleep
        self._rate_limiter = rate_limiter or PerHostRateLimiter(
            _CAREER_DEFAULT_INTERVAL_SECONDS,
            sleep_fn=self._sleep_fn,
        )
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries

    async def _is_allowed_by_robots(self, target_url: str) -> bool:
        scheme, netloc = _validate_http_url(target_url)
        robots_url = f"{scheme}://{netloc}/robots.txt"
        response = await fetch_with_backoff(
            robots_url,
            client=self._client,
            transport=self._transport,
            rate_limiter=self._rate_limiter,
            timeout_seconds=self._timeout_seconds,
            max_retries=self._max_retries,
            sleep_fn=self._sleep_fn,
            return_on_status=frozenset({200, 401, 403, 404, 410}),
        )
        if response.status_code in {401, 403}:
            return False
        if response.status_code in {404, 410}:
            return True
        parser = RobotFileParser()
        parser.parse(response.text.splitlines())
        return parser.can_fetch(USER_AGENT, target_url)

    def _parse_jsonld_jobs(
        self,
        postings: list[dict[str, Any]],
        source: JobSource,
        base_url: str,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]:
        results: list[RawDiscoveredJob] = []
        for idx, posting in enumerate(postings, start=1):
            title = (as_str(posting.get("title")) or as_str(posting.get("name")))[:200]
            if not title:
                continue

            org = as_dict(posting.get("hiringOrganization"))
            company = (as_str(org.get("name")) or source.company_name)[:150]
            location_india = _extract_jsonld_location(posting)
            if not matches_preferences(title, company, location_india, preferences):
                continue

            raw_url = as_str(posting.get("url")) or as_str(posting.get("sameAs"))
            job_url = urljoin(base_url, raw_url) if raw_url else f"{base_url}#job-{idx}"
            description_text = clean_html_text(as_str(posting.get("description")))
            salary_min, salary_max = _extract_jsonld_salary(posting, description_text)

            results.append(
                RawDiscoveredJob(
                    title=title,
                    company=company,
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

    def _parse_html_fallback_jobs(
        self,
        soup: BeautifulSoup,
        source: JobSource,
        base_url: str,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]:
        results: list[RawDiscoveredJob] = []
        seen_urls: set[str] = set()

        def _append_candidate(
            href: str,
            raw_title: str,
            raw_location: str | None,
            raw_text: str,
        ) -> None:
            if not href or _IGNORED_HREF_RE.search(href):
                return
            resolved_url = urljoin(base_url, href)
            if resolved_url in seen_urls:
                return
            title = " ".join(raw_title.split())[:200]
            if not title or len(title) < 2:
                return
            location_india = normalize_india_location(raw_location)
            company = source.company_name[:150]
            if not matches_preferences(title, company, location_india, preferences):
                return
            seen_urls.add(resolved_url)
            salary_min, salary_max = parse_inr_salary_range(raw_text)
            snippet = " ".join(raw_text.split())[:MAX_DESCRIPTION_LENGTH] or None
            results.append(
                RawDiscoveredJob(
                    title=title,
                    company=company,
                    location_india=location_india,
                    job_url=resolved_url,
                    source_id=source.id,
                    source_type=source.source_type,
                    salary_inr_min=salary_min,
                    salary_inr_max=salary_max,
                    description_text=snippet,
                )
            )

        for container in soup.find_all(["article", "li", "div", "section"]):
            marker = " ".join(
                part
                for part in (
                    _tag_attr_str(container, "class"),
                    _tag_attr_str(container, "id"),
                    _tag_attr_str(container, "data-testid"),
                )
                if part
            )
            if not marker or not _JOB_CONTAINER_RE.search(marker):
                continue
            link = container.find("a", href=True)
            if not isinstance(link, Tag):
                continue
            href = _tag_attr_str(link, "href")
            heading = container.find(["h1", "h2", "h3", "h4"])
            title_text = (
                heading.get_text(" ", strip=True)
                if isinstance(heading, Tag)
                else link.get_text(" ", strip=True)
            )
            loc_tag = container.find(class_=re.compile(r"location|city|place", re.I))
            loc_text = loc_tag.get_text(" ", strip=True) if isinstance(loc_tag, Tag) else None
            _append_candidate(href, title_text, loc_text, container.get_text(" ", strip=True))

        if results:
            return results

        for link in soup.find_all("a", href=True):
            href = _tag_attr_str(link, "href")
            if not _JOB_HREF_RE.search(href):
                continue
            title_text = link.get_text(" ", strip=True)
            parent_text = (
                link.parent.get_text(" ", strip=True)
                if isinstance(link.parent, Tag)
                else title_text
            )
            _append_candidate(href, title_text, None, parent_text)

        return results

    async def validate(self, source: JobSource) -> bool:
        """Validate that `source` is a public, robots.txt-permitted, non-walled career page."""
        if source.source_type not in self.source_types:
            return False
        try:
            _validate_http_url(source.source_url)
            if not await self._is_allowed_by_robots(source.source_url):
                return False
            response = await fetch_with_backoff(
                source.source_url,
                client=self._client,
                transport=self._transport,
                rate_limiter=self._rate_limiter,
                timeout_seconds=self._timeout_seconds,
                max_retries=self._max_retries,
                sleep_fn=self._sleep_fn,
                return_on_status=frozenset({401, 403}),
            )
        except SourceFetchPermanentError:
            return False

        if response.status_code in {401, 403}:
            return False

        soup = BeautifulSoup(response.text, "html.parser")
        return not _has_login_or_captcha_wall(response.text, soup, str(response.url))

    async def search(
        self,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]:
        """Check robots.txt politely, skip auth/CAPTCHA walls, and parse JSON-LD or HTML jobs."""
        started = monotonic()
        _validate_http_url(source.source_url)

        if not await self._is_allowed_by_robots(source.source_url):
            _logger.warning(
                "career_page_robots_disallowed",
                adapter="CareerPageHtmlAdapter",
                source_url=source.source_url,
            )
            return []

        response = await fetch_with_backoff(
            source.source_url,
            client=self._client,
            transport=self._transport,
            rate_limiter=self._rate_limiter,
            timeout_seconds=self._timeout_seconds,
            max_retries=self._max_retries,
            sleep_fn=self._sleep_fn,
            return_on_status=frozenset({401, 403}),
        )
        if response.status_code in {401, 403}:
            _logger.warning(
                "career_page_login_wall_skipped",
                adapter="CareerPageHtmlAdapter",
                source_url=source.source_url,
                status_code=response.status_code,
            )
            return []

        soup = BeautifulSoup(response.text, "html.parser")
        final_url = str(response.url) if str(response.url) else source.source_url
        if _has_login_or_captcha_wall(response.text, soup, final_url):
            _logger.warning(
                "career_page_captcha_or_login_detected",
                adapter="CareerPageHtmlAdapter",
                source_url=source.source_url,
            )
            return []

        postings = _extract_jsonld_job_postings(soup)
        if postings:
            jobs = self._parse_jsonld_jobs(postings, source, final_url, preferences)
        else:
            jobs = self._parse_html_fallback_jobs(soup, source, final_url, preferences)

        elapsed_ms = round((monotonic() - started) * 1000)
        _logger.info(
            "career_page_search_completed",
            adapter="CareerPageHtmlAdapter",
            source_url=source.source_url,
            elapsed_ms=elapsed_ms,
            item_count=len(jobs),
        )
        return jobs

    async def read_description(self, url: str) -> str:
        """Read clean description text from a career job URL if permitted by robots.txt."""
        _validate_http_url(url)
        if not await self._is_allowed_by_robots(url):
            _logger.warning("career_page_description_robots_disallowed", source_url=url)
            return ""

        response = await fetch_with_backoff(
            url,
            client=self._client,
            transport=self._transport,
            rate_limiter=self._rate_limiter,
            timeout_seconds=self._timeout_seconds,
            max_retries=self._max_retries,
            sleep_fn=self._sleep_fn,
            return_on_status=frozenset({401, 403}),
        )
        if response.status_code in {401, 403}:
            return ""

        soup = BeautifulSoup(response.text, "html.parser")
        final_url = str(response.url) if str(response.url) else url
        if _has_login_or_captcha_wall(response.text, soup, final_url):
            return ""

        postings = _extract_jsonld_job_postings(soup)
        if postings:
            desc = clean_html_text(as_str(postings[0].get("description")))
            if desc:
                return desc

        main_tag = soup.find(["main", "article"]) or soup.body or soup
        return " ".join(main_tag.get_text(" ", strip=True).split())[:MAX_DESCRIPTION_LENGTH]
