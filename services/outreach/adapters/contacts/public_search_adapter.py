"""Polite public search HTTP adapter implementing PORT-005 (`ContactFinder`, INT-006)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import httpx
from jobgers_shared.core_ports import DotEnvSecretStore, SecretStore
from jobgers_shared.errors import DomainError
from jobgers_shared.logging import get_logger

from services.outreach.domain.entities import MAX_CONTACTS
from services.outreach.ports.contact_finder import PublicContact

_logger = get_logger("services.outreach.adapters.contacts")
_USER_AGENT = "Jobgers-Personal/0.1"


def _parse_public_contacts(payload: Any) -> list[PublicContact]:
    raw_items: list[Any]
    if isinstance(payload, list):
        raw_items = cast(list[Any], payload)
    elif isinstance(payload, Mapping):
        m = cast(Mapping[str, Any], payload)
        cand = m.get("contacts") if isinstance(m.get("contacts"), list) else m.get("results")
        raw_items = cast(list[Any], cand) if isinstance(cand, list) else []
    else:
        return []

    parsed: list[PublicContact] = []
    for item in raw_items:
        if not isinstance(item, Mapping):
            continue
        m = cast(Mapping[str, Any], item)
        name = str(m.get("name") or "").strip()
        title = str(m.get("title") or "").strip()
        profile_url = str(m.get("profile_url") or m.get("url") or "").strip()
        if name and title and profile_url.startswith(("http://", "https://")):
            parsed.append(PublicContact(name=name, title=title, profile_url=profile_url))
            if len(parsed) >= MAX_CONTACTS:
                break
    return parsed


class PublicSearchContactAdapter:
    """On-demand public hiring manager contact lookup (`INT-006`, max 5, zero bulk harvesting)."""

    def __init__(
        self,
        *,
        search_url: str,
        secret_store: SecretStore | None = None,
        api_key_env_var: str = "OUTREACH_CONTACT_API_KEY",
        timeout_seconds: float = 10.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._search_url = search_url.strip()
        self._secret_store: SecretStore = secret_store or DotEnvSecretStore(Path(".env"))
        self._api_key_env_var = api_key_env_var
        self._timeout_seconds = timeout_seconds
        self._client = client

    async def find_hiring_managers(
        self, company: str, role: str, location: str
    ) -> list[PublicContact]:
        """Query configured public search API for <= 5 hiring manager contacts (no PII logged)."""
        if not self._search_url or not company.strip():
            return []

        headers: dict[str, str] = {"User-Agent": _USER_AGENT, "Accept": "application/json"}
        api_key = self._secret_store.get_secret(self._api_key_env_var)
        if api_key and api_key.strip():
            headers["Authorization"] = f"Bearer {api_key.strip()}"
        params: dict[str, str | int] = {
            "company": company.strip(),
            "role": role.strip(),
            "location": location.strip(),
            "limit": MAX_CONTACTS,
        }

        try:
            if self._client is not None:
                response = await self._client.get(
                    self._search_url, params=params, headers=headers, timeout=self._timeout_seconds
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout_seconds) as owned:
                    response = await owned.get(self._search_url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            _logger.warning("outreach_public_search_http_error", error=type(exc).__name__)
            raise DomainError(
                "CONTACT_LOOKUP_UNAVAILABLE",
                "Public contact search provider is unreachable or timed out.",
                status_code=503,
            ) from exc

        if response.status_code == 404:
            return []
        if response.status_code >= 400:
            _logger.warning("outreach_public_search_bad_status", status_code=response.status_code)
            raise DomainError(
                "CONTACT_LOOKUP_UNAVAILABLE",
                f"Public contact search returned HTTP {response.status_code}.",
                status_code=503,
            )

        try:
            payload = response.json()
        except Exception as exc:
            _logger.warning("outreach_public_search_invalid_json")
            raise DomainError(
                "CONTACT_LOOKUP_UNAVAILABLE",
                "Public contact search returned malformed JSON.",
                status_code=503,
            ) from exc

        return _parse_public_contacts(payload)
