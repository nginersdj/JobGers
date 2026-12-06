"""INT-002 Apify Platform adapters for LinkedIn and Naukri job actors."""

from __future__ import annotations

import asyncio
import random
from abc import ABC
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from time import monotonic
from typing import Any, cast
from urllib.parse import urlsplit

from apify_client import ApifyClient
from jobgers_shared.core_ports import DotEnvSecretStore, SecretStore
from jobgers_shared.logging import get_logger

from services.discovery.adapters.sources._common import (
    MAX_DESCRIPTION_LENGTH,
    SourceAdapterError,
    as_dict,
    as_str,
    clean_html_text,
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

_logger = get_logger("services.discovery.adapters.sources.apify")

_APIFY_HARD_MAX_RESULTS = 30
_APIFY_TOKEN_ENV_KEY = "APIFY_API_TOKEN"
_CREDIT_WARNING_THRESHOLD = 0.80
_PERMANENT_HTTP_STATUSES: frozenset[int] = frozenset({400, 401, 403, 404})
_PERMANENT_APIFY_ERROR_TYPES: frozenset[str] = frozenset(
    {"user-or-token-not-found", "record-not-found", "token-not-found", "insufficient-permissions"}
)
_FAILED_RUN_STATUSES: frozenset[str] = frozenset({"FAILED", "ABORTED", "TIMED-OUT", "TIMING-OUT"})


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    return None


def _first_str(item: Mapping[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        val = as_str(item.get(key))
        if val:
            return val
    return ""


def _scrub_token(message: str, token: str | None) -> str:
    if not token:
        return message
    return message.replace(token, "[REDACTED]")


def _default_apify_client_factory(token: str) -> Any:
    return ApifyClient(token)


def _extract_usage_ratio_from_mapping(data: Mapping[str, Any]) -> float | None:
    for key in ("usageRatio", "creditUsageRatio", "usage_ratio"):
        direct = _as_float(data.get(key))
        if direct is not None:
            return direct

    for used_key, limit_key in (
        ("monthlyUsageUsd", "maxMonthlyUsageUsd"),
        ("usageUsd", "usageLimitUsd"),
        ("usedCreditsUsd", "monthlyCreditLimitUsd"),
    ):
        used = _as_float(data.get(used_key))
        limit = _as_float(data.get(limit_key))
        if used is not None and limit is not None and limit > 0:
            return used / limit

    plan = as_dict(data.get("plan"))
    usage = as_dict(data.get("usage"))
    current_period = as_dict(data.get("currentBillingPeriod"))
    max_monthly = _as_float(plan.get("maxMonthlyUsageUsd")) or _as_float(
        data.get("maxMonthlyUsageUsd")
    )
    monthly_used = (
        _as_float(usage.get("monthlyUsageUsd"))
        or _as_float(current_period.get("usageUsd"))
        or _as_float(data.get("monthlyUsageUsd"))
    )
    if monthly_used is not None and max_monthly is not None and max_monthly > 0:
        return monthly_used / max_monthly

    for nested_key in ("meta", "stats", "usageInfo"):
        nested = as_dict(data.get(nested_key))
        if nested:
            nested_ratio = _extract_usage_ratio_from_mapping(nested)
            if nested_ratio is not None:
                return nested_ratio
    return None


def _classify_apify_exception(exc: Exception, token: str) -> tuple[bool, str]:
    """Return `(is_permanent, scrubbed_message)` for an Apify failure."""
    status_code = getattr(exc, "status_code", None)
    error_type = as_str(getattr(exc, "type", None)).lower()
    raw_msg = _scrub_token(str(exc) or type(exc).__name__, token)

    if isinstance(status_code, int) and status_code in _PERMANENT_HTTP_STATUSES:
        return True, f"Apify permanent error ({status_code}): {raw_msg}"
    if error_type in _PERMANENT_APIFY_ERROR_TYPES:
        return True, f"Apify permanent error ({error_type}): {raw_msg}"
    return False, f"Apify transient error ({type(exc).__name__}): {raw_msg}"


class _BaseApifyJobAdapter(ABC):
    """Shared Apify actor runner, secret lookup, credit guard, and error mapping (INT-002)."""

    source_types: frozenset[SourceType]
    _actor_env_key: str
    _adapter_name: str
    _title_keys: tuple[str, ...]
    _url_keys: tuple[str, ...]
    _company_keys: tuple[str, ...] = ("companyName", "company")
    _location_keys: tuple[str, ...]
    _description_keys: tuple[str, ...]
    _salary_keys: tuple[str, ...]

    def __init__(
        self,
        *,
        secret_store: SecretStore | None = None,
        client_factory: Callable[[str], Any] | None = None,
        poll_interval_seconds: float = 30.0,
        max_wait_seconds: float = 180.0,
        max_results: int = _APIFY_HARD_MAX_RESULTS,
        on_credit_warning: Callable[[float], None] | None = None,
        max_retries: int = 3,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._secret_store: SecretStore = secret_store or DotEnvSecretStore(Path(".env"))
        self._client_factory = client_factory or _default_apify_client_factory
        self._poll_interval_seconds = max(0.0, float(poll_interval_seconds))
        self._max_wait_seconds = max(1.0, float(max_wait_seconds))
        self._max_results = min(max(1, int(max_results)), _APIFY_HARD_MAX_RESULTS)
        self._on_credit_warning = on_credit_warning
        self._max_retries = max(0, int(max_retries))
        self._sleep_fn = sleep_fn or asyncio.sleep

    def _resolve_credentials(self) -> tuple[str, str]:
        token = (self._secret_store.get_secret(_APIFY_TOKEN_ENV_KEY) or "").strip()
        if not token:
            raise SourceFetchPermanentError(
                f"{_APIFY_TOKEN_ENV_KEY} is missing or empty in SecretStore."
            )
        actor_id = (self._secret_store.get_secret(self._actor_env_key) or "").strip()
        if not actor_id:
            raise SourceFetchPermanentError(
                f"{self._actor_env_key} is missing or empty in SecretStore."
            )
        return token, actor_id

    def _build_run_input(
        self,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> dict[str, Any]:
        location = preferences.cities[0] if preferences.cities else "India"
        query = " ".join(preferences.target_titles) if preferences.target_titles else ""
        return {
            "searchUrl": source.source_url,
            "startUrls": [{"url": source.source_url}],
            "queries": list(preferences.target_titles),
            "title": query,
            "location": location,
            "maxItems": self._max_results,
            "maxResults": self._max_results,
        }

    def _map_item(
        self,
        raw_item: dict[str, Any],
        source: JobSource,
    ) -> RawDiscoveredJob | None:
        title = _first_str(raw_item, self._title_keys)[:200]
        job_url = _first_str(raw_item, self._url_keys)
        if not title or not job_url:
            return None

        company = (_first_str(raw_item, self._company_keys) or source.company_name)[:150]
        location_india = normalize_india_location(_first_str(raw_item, self._location_keys))

        raw_desc = _first_str(raw_item, self._description_keys)
        description_text = (
            clean_html_text(raw_desc, max_length=MAX_DESCRIPTION_LENGTH)
            if "<" in raw_desc
            else (raw_desc[:MAX_DESCRIPTION_LENGTH] or None)
        )

        salary_raw = _first_str(raw_item, self._salary_keys)
        salary_min, salary_max = parse_inr_salary_range(salary_raw or description_text)

        return RawDiscoveredJob(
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

    async def _maybe_emit_credit_warning(self, client: Any, run_data: dict[str, Any]) -> None:
        if self._on_credit_warning is None:
            return
        usage_ratio = _extract_usage_ratio_from_mapping(run_data)
        if usage_ratio is None and hasattr(client, "user"):
            try:
                user_raw = await asyncio.to_thread(lambda: client.user("me").get())
                user_data = as_dict(user_raw)
                if user_data:
                    usage_ratio = _extract_usage_ratio_from_mapping(user_data)
            except Exception:
                usage_ratio = None

        if usage_ratio is not None and usage_ratio >= _CREDIT_WARNING_THRESHOLD:
            self._on_credit_warning(usage_ratio)
            _logger.warning(
                "apify_credit_warning",
                adapter=self._adapter_name,
                usage_ratio=round(usage_ratio, 4),
            )

    async def _execute_actor_once(
        self,
        client: Any,
        actor_id: str,
        run_input: dict[str, Any],
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        wait_secs = int(self._poll_interval_seconds)
        timeout_secs = int(self._max_wait_seconds)
        run_raw = await asyncio.wait_for(
            asyncio.to_thread(
                lambda: client.actor(actor_id).call(
                    run_input=run_input,
                    wait_secs=wait_secs,
                    timeout_secs=timeout_secs,
                )
            ),
            timeout=self._max_wait_seconds,
        )
        run_data = as_dict(run_raw)
        if not run_data:
            raise SourceAdapterError("Apify actor run returned empty metadata.")

        run_status = as_str(run_data.get("status")).upper()
        if run_status in _FAILED_RUN_STATUSES:
            raise SourceAdapterError(f"Apify actor run ended with status {run_status}.")

        dataset_id = as_str(run_data.get("defaultDatasetId"))
        if not dataset_id:
            return run_data, []

        page = await asyncio.wait_for(
            asyncio.to_thread(
                lambda: client.dataset(dataset_id).list_items(limit=self._max_results)
            ),
            timeout=self._max_wait_seconds,
        )
        raw_items = getattr(page, "items", None)
        if raw_items is None and isinstance(page, Mapping):
            raw_items = cast(Mapping[str, Any], page).get("items", [])
        items = [as_dict(entry) for entry in list(raw_items or [])[: self._max_results]]
        return run_data, items

    async def validate(self, source: JobSource) -> bool:
        """Validate source URL, SecretStore credentials, and Apify access without scraping."""
        if source.source_type not in self.source_types:
            return False
        parsed = urlsplit(source.source_url.strip())
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            return False
        try:
            token, _actor_id = self._resolve_credentials()
        except SourceFetchPermanentError:
            return False

        client = self._client_factory(token)
        if hasattr(client, "user"):
            try:
                await asyncio.to_thread(lambda: client.user("me").get())
            except Exception as exc:
                is_perm, _ = _classify_apify_exception(exc, token)
                if is_perm:
                    return False
        return True

    async def search(
        self,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]:
        """Run the configured Apify actor, enforce the 30-item cap, and return normalized jobs."""
        started = monotonic()
        parsed = urlsplit(source.source_url.strip())
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            raise SourceFetchPermanentError(f"Invalid Apify source URL: {source.source_url}")

        token, actor_id = self._resolve_credentials()
        client = self._client_factory(token)
        run_input = self._build_run_input(source, preferences)

        total_attempts = 1 + self._max_retries
        last_error_msg = "Apify actor execution failed."
        run_data: dict[str, Any] = {}
        raw_items: list[dict[str, Any]] = []

        for attempt in range(total_attempts):
            try:
                run_data, raw_items = await self._execute_actor_once(client, actor_id, run_input)
                break
            except SourceFetchPermanentError:
                raise
            except Exception as exc:
                is_permanent, scrubbed_msg = _classify_apify_exception(exc, token)
                if is_permanent:
                    raise SourceFetchPermanentError(scrubbed_msg) from exc
                last_error_msg = scrubbed_msg

            if attempt + 1 < total_attempts:
                base = 0.5 * (2**attempt)
                delay = base + random.uniform(0.0, 0.25 * base)
                await self._sleep_fn(delay)
        else:
            raise SourceAdapterError(last_error_msg)

        await self._maybe_emit_credit_warning(client, run_data)

        jobs: list[RawDiscoveredJob] = []
        for raw_item in raw_items[: self._max_results]:
            mapped = self._map_item(raw_item, source)
            if mapped is None:
                continue
            if not matches_preferences(
                mapped.title,
                mapped.company,
                mapped.location_india,
                preferences,
            ):
                continue
            jobs.append(mapped)
            if len(jobs) >= self._max_results:
                break

        elapsed_ms = round((monotonic() - started) * 1000)
        _logger.info(
            "apify_search_completed",
            adapter=self._adapter_name,
            actor_id=actor_id,
            source_url=source.source_url,
            elapsed_ms=elapsed_ms,
            item_count=len(jobs),
        )
        return jobs

    async def read_description(self, url: str) -> str:
        """Return empty string without direct scraping (LinkedIn/Naukri ToS compliance, NFR-007)."""
        del url
        return ""


class ApifyLinkedInAdapter(_BaseApifyJobAdapter):
    """INT-002 Apify adapter for LinkedIn Jobs actor datasets."""

    source_types: frozenset[SourceType] = frozenset({"apify_linkedin"})
    _actor_env_key = "APIFY_LINKEDIN_ACTOR_ID"
    _adapter_name = "ApifyLinkedInAdapter"
    _title_keys = ("title", "jobTitle", "positionName")
    _url_keys = ("jobUrl", "url", "link", "applyUrl")
    _location_keys = ("location", "jobLocation")
    _description_keys = ("descriptionText", "description", "jobDescription")
    _salary_keys = ("salary", "salaryInfo")


class ApifyNaukriAdapter(_BaseApifyJobAdapter):
    """INT-002 Apify adapter for Naukri Jobs actor datasets."""

    source_types: frozenset[SourceType] = frozenset({"apify_naukri"})
    _actor_env_key = "APIFY_NAUKRI_ACTOR_ID"
    _adapter_name = "ApifyNaukriAdapter"
    _title_keys = ("title", "jobTitle")
    _url_keys = ("jdURL", "jobUrl", "url", "link")
    _location_keys = ("location", "city")
    _description_keys = ("jobDescription", "descriptionText", "description")
    _salary_keys = ("salary", "ctc")
