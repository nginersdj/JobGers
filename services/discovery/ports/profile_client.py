"""SVC-001 ProfileClient port protocol and HTTP adapter (`API-001`)."""

from __future__ import annotations

import importlib
from collections.abc import Mapping
from types import TracebackType
from typing import Any, Protocol, cast

from jobgers_shared.errors import DomainError

from services.discovery.domain.entities import SearchPreferences


class ProfileClient(Protocol):
    """Port for reading search preferences from SVC-001 (`API-001`)."""

    async def get_preferences(
        self,
        correlation_id: str | None = None,
    ) -> SearchPreferences: ...


class _HttpResponse(Protocol):
    status_code: int

    def json(self) -> Any: ...


class _AsyncHttpClient(Protocol):
    async def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> _HttpResponse: ...

    async def __aenter__(self) -> _AsyncHttpClient: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool | None: ...


def _clean_str_tuple(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, list):
        return ()
    items = cast(list[Any], raw)
    return tuple(str(item).strip() for item in items if str(item).strip())


def _parse_preferences_payload(data: Mapping[str, Any]) -> SearchPreferences:
    raw_profile = data.get("profile", data)
    if not isinstance(raw_profile, Mapping):
        return SearchPreferences()
    profile = cast(Mapping[str, Any], raw_profile)

    titles = _clean_str_tuple(profile.get("target_titles", []))

    raw_locs = profile.get("preferred_locations", {})
    cities: tuple[str, ...] = ()
    remote_india = True
    if isinstance(raw_locs, Mapping):
        locs = cast(Mapping[str, Any], raw_locs)
        cities = _clean_str_tuple(locs.get("cities", []))
        remote_india = bool(locs.get("remote_india", True))

    exp_level = str(profile.get("experience_level") or "Senior")
    raw_min_sal = profile.get("min_salary_inr")
    min_salary_inr = int(raw_min_sal) if isinstance(raw_min_sal, int) else None

    exclusions = _clean_str_tuple(profile.get("exclusions", []))

    return SearchPreferences(
        target_titles=titles,
        cities=cities,
        remote_india=remote_india,
        experience_level=exp_level,
        min_salary_inr=min_salary_inr,
        exclusions=exclusions,
    )


class HttpProfileClient:
    """Async HTTP client calling SVC-001 `GET /v1/profile` (`API-001`)."""

    def __init__(
        self,
        base_url: str,
        session_secret: str,
        *,
        client: _AsyncHttpClient | None = None,
        timeout_seconds: float = 5.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._session_secret = session_secret
        self._client = client
        self._timeout_seconds = timeout_seconds

    async def get_preferences(
        self,
        correlation_id: str | None = None,
    ) -> SearchPreferences:
        """Fetch search preferences from SVC-001 `GET /v1/profile`."""
        httpx_mod: Any = importlib.import_module("httpx")
        http_error_cls = cast(type[Exception], httpx_mod.HTTPError)
        url = f"{self._base_url}/v1/profile"
        headers: dict[str, str] = {"X-Jobgers-Session": self._session_secret}
        if correlation_id:
            headers["X-Correlation-ID"] = correlation_id

        try:
            if self._client is not None:
                response = await self._client.get(url, headers=headers)
            else:
                client_cm = cast(
                    _AsyncHttpClient,
                    httpx_mod.AsyncClient(timeout=self._timeout_seconds),
                )
                async with client_cm as owned:
                    response = await owned.get(url, headers=headers)
        except http_error_cls as exc:
            raise DomainError(
                "PROFILE_SERVICE_UNAVAILABLE",
                f"Failed to fetch preferences from profile-service: {type(exc).__name__}",
                status_code=502,
            ) from exc

        if response.status_code == 404:
            return SearchPreferences()

        if response.status_code >= 400:
            raise DomainError(
                "PROFILE_SERVICE_UNAVAILABLE",
                f"profile-service returned status {response.status_code}",
                status_code=502,
            )

        payload = response.json()
        if not isinstance(payload, Mapping):
            return SearchPreferences()
        return _parse_preferences_payload(cast(Mapping[str, Any], payload))
