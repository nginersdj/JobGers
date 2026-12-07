"""Strictly read-only Gmail REST OAuth adapter (`PORT-003`, `SEC-004`, `INT-005`)."""

from __future__ import annotations

import base64
from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast

import httpx
from jobgers_shared.core_ports import SecretStore
from services.email_sync.adapters.email.imap_adapter import (
    decode_mime_header,
    parse_email_datetime,
    parse_rfc822_email_bytes,
)
from services.email_sync.domain.entities import (
    MAX_SENDER_LENGTH,
    MAX_SNIPPET_LENGTH,
    MAX_SUBJECT_LENGTH,
    normalize_utc,
    truncate_snippet,
)
from services.email_sync.ports.email_reader import (
    EmailAuthExpiredError,
    EmailHeader,
    EmailProviderUnreachableError,
    EmailSnippet,
)

GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
REQUIRED_SCOPES: tuple[str, ...] = (GMAIL_READONLY_SCOPE,)
_GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"


class GmailOAuthAdapter:
    """Direct `httpx` REST adapter using `gmail.readonly` scope ONLY (zero vendor SDKs)."""

    readonly_scope: str = GMAIL_READONLY_SCOPE

    def __init__(
        self,
        *,
        secret_store: SecretStore,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 15.0,
        api_base_url: str = _GMAIL_API_BASE,
        token_url: str = _OAUTH_TOKEN_URL,
    ) -> None:
        self._secret_store = secret_store
        self._client = client
        self._timeout_seconds = timeout_seconds
        self._api_base_url = api_base_url.rstrip("/")
        self._token_url = token_url
        self._access_token: str | None = None
        self._gmail_id_by_message_id: dict[str, str] = {}

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        data: dict[str, str] | None = None,
    ) -> httpx.Response:
        try:
            if self._client is not None:
                return await self._client.request(
                    method,
                    url,
                    headers=headers,
                    params=params,
                    data=data,
                    timeout=self._timeout_seconds,
                )
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as owned:
                return await owned.request(
                    method,
                    url,
                    headers=headers,
                    params=params,
                    data=data,
                )
        except httpx.HTTPError as exc:
            raise EmailProviderUnreachableError("Failed to contact Gmail API.") from exc

    async def _ensure_access_token(self, *, force_refresh: bool = False) -> str:
        if self._access_token and not force_refresh:
            return self._access_token

        static_token = (self._secret_store.get_secret("EMAIL_GMAIL_ACCESS_TOKEN") or "").strip()
        if static_token and not force_refresh:
            self._access_token = static_token
            return static_token

        client_id = (self._secret_store.get_secret("EMAIL_GMAIL_CLIENT_ID") or "").strip()
        client_secret = (self._secret_store.get_secret("EMAIL_GMAIL_CLIENT_SECRET") or "").strip()
        refresh_token = (self._secret_store.get_secret("EMAIL_GMAIL_REFRESH_TOKEN") or "").strip()
        if not client_id or not client_secret or not refresh_token:
            raise EmailAuthExpiredError("Gmail OAuth credentials are missing.")

        response = await self._request(
            "POST",
            self._token_url,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
                "scope": GMAIL_READONLY_SCOPE,
            },
        )
        if response.status_code in (400, 401, 403):
            raise EmailAuthExpiredError("Gmail OAuth refresh token is expired or revoked.")
        if response.status_code >= 500:
            raise EmailProviderUnreachableError("Gmail OAuth token endpoint unavailable.")

        raw_body = response.json()
        if not isinstance(raw_body, Mapping):
            raise EmailAuthExpiredError("Gmail OAuth token response lacked an access_token.")
        body = cast(Mapping[str, Any], raw_body)
        raw_access_token = body.get("access_token")
        if not isinstance(raw_access_token, str) or not raw_access_token:
            raise EmailAuthExpiredError("Gmail OAuth token response lacked an access_token.")

        scope_str = str(body.get("scope") or "")
        if scope_str and GMAIL_READONLY_SCOPE not in scope_str.split():
            raise EmailAuthExpiredError("Gmail OAuth token lacks gmail.readonly scope.")

        self._access_token = raw_access_token
        return self._access_token

    async def _gmail_get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> Mapping[str, Any]:
        token = await self._ensure_access_token()
        url = f"{self._api_base_url}{path}"
        response = await self._request(
            "GET",
            url,
            headers={"Authorization": f"Bearer {token}"},
            params=params,
        )
        if response.status_code == 401:
            token = await self._ensure_access_token(force_refresh=True)
            response = await self._request(
                "GET",
                url,
                headers={"Authorization": f"Bearer {token}"},
                params=params,
            )

        if response.status_code in (401, 403):
            raise EmailAuthExpiredError("Gmail API rejected authorization.")
        if response.status_code >= 500 or response.status_code == 429:
            raise EmailProviderUnreachableError(
                f"Gmail API returned transient HTTP {response.status_code}."
            )
        if response.status_code != 200:
            raise EmailProviderUnreachableError(
                f"Gmail API returned unexpected HTTP {response.status_code}."
            )
        data = response.json()
        if not isinstance(data, Mapping):
            raise EmailProviderUnreachableError("Gmail API returned malformed JSON.")
        return cast(Mapping[str, Any], data)

    @staticmethod
    def _extract_headers(payload: Mapping[str, Any]) -> dict[str, str]:
        headers_raw = payload.get("headers", [])
        result: dict[str, str] = {}
        if isinstance(headers_raw, list):
            for entry in cast(list[Any], headers_raw):
                if isinstance(entry, Mapping):
                    m = cast(Mapping[str, Any], entry)
                    name = str(m.get("name") or "").strip().lower()
                    val = str(m.get("value") or "").strip()
                    if name:
                        result[name] = val
        return result

    async def test_connection(self) -> bool:
        """Verify `gmail.readonly` OAuth access via `GET /profile`."""
        profile = await self._gmail_get("/profile")
        return bool(profile.get("emailAddress"))

    async def list_messages(self, since: datetime) -> list[EmailHeader]:
        """List read-only Gmail message metadata since `since` UTC timestamp."""
        since_utc = normalize_utc(since)
        epoch_seconds = int(since_utc.timestamp())
        listing = await self._gmail_get(
            "/messages",
            params={"q": f"after:{epoch_seconds}", "maxResults": 200},
        )
        raw_messages = listing.get("messages", [])
        if not isinstance(raw_messages, list):
            return []

        headers: list[EmailHeader] = []
        for item in cast(list[Any], raw_messages):
            if not isinstance(item, Mapping):
                continue
            gmail_id = str(cast(Mapping[str, Any], item).get("id") or "").strip()
            if not gmail_id:
                continue
            meta = await self._gmail_get(
                f"/messages/{gmail_id}",
                params={
                    "format": "metadata",
                    "metadataHeaders": ["Message-ID", "From", "Subject", "Date"],
                },
            )
            payload = meta.get("payload")
            hdrs = (
                self._extract_headers(cast(Mapping[str, Any], payload))
                if isinstance(payload, Mapping)
                else {}
            )
            rfc_id = decode_mime_header(hdrs.get("message-id")) or gmail_id
            sender = decode_mime_header(hdrs.get("from"))[:MAX_SENDER_LENGTH] or "unknown@unknown"
            subject = decode_mime_header(hdrs.get("subject"))[:MAX_SUBJECT_LENGTH] or "(no subject)"
            received_at = parse_email_datetime(hdrs.get("date"))
            if received_at < since_utc:
                continue
            self._gmail_id_by_message_id[rfc_id] = gmail_id
            headers.append(
                EmailHeader(
                    provider_message_id=rfc_id,
                    sender=sender,
                    subject=subject,
                    received_at=received_at,
                )
            )

        headers.sort(key=lambda h: h.received_at)
        return headers

    async def get_snippet(self, msg_id: str) -> EmailSnippet:
        """Fetch raw/minimized Gmail message (`<=400` chars) by RFC 822 `Message-ID`."""
        gmail_id = self._gmail_id_by_message_id.get(msg_id)
        if gmail_id is None:
            listing = await self._gmail_get(
                "/messages",
                params={"q": f"rfc822msgid:{msg_id}", "maxResults": 1},
            )
            raw_messages = listing.get("messages", [])
            if isinstance(raw_messages, list) and raw_messages:
                items = cast(list[Any], raw_messages)
                first = items[0]
                if isinstance(first, Mapping):
                    gmail_id = str(cast(Mapping[str, Any], first).get("id") or "").strip()
        if not gmail_id:
            gmail_id = msg_id

        raw_msg = await self._gmail_get(f"/messages/{gmail_id}", params={"format": "raw"})
        raw_b64 = raw_msg.get("raw")
        if isinstance(raw_b64, str) and raw_b64:
            padded = raw_b64 + "=" * (-len(raw_b64) % 4)
            decoded_bytes = base64.urlsafe_b64decode(padded.encode("ascii"))
            return parse_rfc822_email_bytes(decoded_bytes, fallback_message_id=msg_id)

        payload = raw_msg.get("payload")
        hdrs = (
            self._extract_headers(cast(Mapping[str, Any], payload))
            if isinstance(payload, Mapping)
            else {}
        )
        return EmailSnippet(
            provider_message_id=decode_mime_header(hdrs.get("message-id")) or msg_id,
            sender=decode_mime_header(hdrs.get("from"))[:MAX_SENDER_LENGTH] or "unknown@unknown",
            subject=decode_mime_header(hdrs.get("subject"))[:MAX_SUBJECT_LENGTH] or "(no subject)",
            received_at=parse_email_datetime(hdrs.get("date")),
            snippet=truncate_snippet(str(raw_msg.get("snippet") or ""), MAX_SNIPPET_LENGTH),
        )
