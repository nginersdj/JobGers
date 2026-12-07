"""Strictly read-only IMAP TLS adapter (`PORT-003`, `SEC-004`, `RISK-T05`) & RFC 822 parser."""

from __future__ import annotations

import asyncio
import email.header
import email.parser
import email.policy
import html
import imaplib
import re
import ssl
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from typing import Any, cast

from jobgers_shared.core_ports import SecretStore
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

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_AUTH_ERROR_MARKERS = (
    "authenticationfailed",
    "invalid credentials",
    "login failed",
    "authenticate",
    "bad credentials",
    "auth",
)


def decode_mime_header(raw_value: Any) -> str:
    if raw_value is None:
        return ""
    text = str(raw_value).strip()
    if not text:
        return ""
    if "=?" not in text:
        return " ".join(text.split())
    try:
        parts = email.header.decode_header(text)
        decoded_chunks: list[str] = []
        for chunk, charset in parts:
            if isinstance(chunk, bytes):
                enc = charset or "utf-8"
                try:
                    decoded_chunks.append(chunk.decode(enc, errors="replace"))
                except LookupError:
                    decoded_chunks.append(chunk.decode("utf-8", errors="replace"))
            else:
                decoded_chunks.append(str(chunk))
        return " ".join("".join(decoded_chunks).split())
    except Exception:
        return " ".join(text.split())


def parse_email_datetime(raw_date: Any) -> datetime:
    if raw_date is None:
        return datetime.now(UTC)
    try:
        parsed = parsedate_to_datetime(str(raw_date).strip())
        return normalize_utc(parsed)
    except Exception:
        return datetime.now(UTC)


def _extract_part_text(part: EmailMessage) -> str:
    payload = part.get_payload(decode=True)
    if isinstance(payload, bytes):
        charset = part.get_content_charset() or "utf-8"
        try:
            return payload.decode(charset, errors="replace")
        except LookupError:
            return payload.decode("utf-8", errors="replace")
    raw_content = part.get_content()
    return str(raw_content) if raw_content is not None else ""


def _extract_body_snippet(msg: EmailMessage) -> str:
    plain_parts: list[str] = []
    html_parts: list[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            if part.is_multipart():
                continue
            disposition = str(part.get_content_disposition() or "").lower()
            if disposition == "attachment":
                continue
            ctype = part.get_content_type().lower()
            if ctype == "text/plain":
                plain_parts.append(_extract_part_text(part))
            elif ctype == "text/html":
                html_parts.append(_extract_part_text(part))
    else:
        ctype = msg.get_content_type().lower()
        if ctype == "text/html":
            html_parts.append(_extract_part_text(msg))
        else:
            plain_parts.append(_extract_part_text(msg))

    if plain_parts:
        raw_text = " ".join(plain_parts)
    elif html_parts:
        stripped = _HTML_TAG_RE.sub(" ", " ".join(html_parts))
        raw_text = html.unescape(stripped)
    else:
        raw_text = ""

    return truncate_snippet(raw_text, MAX_SNIPPET_LENGTH)


def parse_rfc822_email_bytes(
    raw_bytes: bytes,
    *,
    fallback_message_id: str | None = None,
) -> EmailSnippet:
    """Parse raw RFC 822 / MIME bytes into a minimized `EmailSnippet` (`<=400` chars)."""
    msg = email.parser.BytesParser(policy=email.policy.default).parsebytes(raw_bytes)

    raw_msg_id = decode_mime_header(msg.get("Message-ID"))
    provider_message_id = raw_msg_id or (fallback_message_id or "missing-message-id")
    sender = decode_mime_header(msg.get("From"))[:MAX_SENDER_LENGTH] or "unknown@unknown"
    subject = decode_mime_header(msg.get("Subject"))[:MAX_SUBJECT_LENGTH] or "(no subject)"
    received_at = parse_email_datetime(msg.get("Date"))
    snippet = _extract_body_snippet(msg)

    return EmailSnippet(
        provider_message_id=provider_message_id,
        sender=sender,
        subject=subject,
        received_at=received_at,
        snippet=snippet,
    )


def _is_auth_error(exc: BaseException) -> bool:
    detail = str(exc).lower()
    return any(marker in detail for marker in _AUTH_ERROR_MARKERS)


def _default_imap_factory(host: str, port: int) -> imaplib.IMAP4_SSL:
    context = ssl.create_default_context()
    return imaplib.IMAP4_SSL(host=host, port=port, ssl_context=context)


class ImapReadOnlyAdapter:
    """Strictly read-only `PORT-003` IMAP TLS adapter (`readonly=True`, `BODY.PEEK`)."""

    def __init__(
        self,
        *,
        secret_store: SecretStore,
        imap_host: str | None = None,
        imap_port: int = 993,
        username: str | None = None,
        folder: str = "INBOX",
        imap_factory: Callable[[str, int], Any] | None = None,
    ) -> None:
        self._secret_store = secret_store
        self._imap_host = imap_host
        self._imap_port = imap_port
        self._username = username
        self._folder = folder.strip() or "INBOX"
        self._imap_factory = imap_factory or _default_imap_factory
        self._uid_by_message_id: dict[str, bytes] = {}
        self._snippet_cache: dict[str, EmailSnippet] = {}

    def _resolve_credentials(self) -> tuple[str, str, str]:
        host = (self._imap_host or self._secret_store.get_secret("EMAIL_IMAP_HOST") or "").strip()
        if not host:
            raise EmailProviderUnreachableError("EMAIL_IMAP_HOST is not configured.")
        username = (
            self._username or self._secret_store.get_secret("EMAIL_IMAP_USERNAME") or ""
        ).strip()
        password = (self._secret_store.get_secret("EMAIL_IMAP_APP_PASSWORD") or "").strip()
        if not username or not password:
            raise EmailAuthExpiredError("IMAP username or App Password is missing.")
        return host, username, password

    def _open_readonly_session(self) -> Any:
        host, username, password = self._resolve_credentials()
        try:
            conn = self._imap_factory(host, self._imap_port)
        except (OSError, TimeoutError, ssl.SSLError, imaplib.IMAP4.abort) as exc:
            raise EmailProviderUnreachableError(f"Failed to connect to IMAP host: {host}") from exc

        try:
            status, _ = conn.login(username, password)
            if status != "OK":
                raise EmailAuthExpiredError("IMAP login rejected.")
            sel_status, _ = conn.select(self._folder, readonly=True)
            if sel_status != "OK":
                raise EmailProviderUnreachableError(
                    f"Unable to select IMAP folder '{self._folder}' in read-only mode."
                )
            return conn
        except EmailAuthExpiredError:
            self._safe_logout(conn)
            raise
        except EmailProviderUnreachableError:
            self._safe_logout(conn)
            raise
        except imaplib.IMAP4.error as exc:
            self._safe_logout(conn)
            if _is_auth_error(exc):
                raise EmailAuthExpiredError("IMAP authentication failed.") from exc
            raise EmailProviderUnreachableError("IMAP protocol error.") from exc
        except (OSError, TimeoutError, ssl.SSLError) as exc:
            self._safe_logout(conn)
            raise EmailProviderUnreachableError("IMAP network error.") from exc

    @staticmethod
    def _safe_logout(conn: Any) -> None:
        with suppress(Exception):
            conn.logout()

    @staticmethod
    def _extract_raw_bytes(fetch_data: Any) -> bytes | None:
        if not isinstance(fetch_data, list):
            return None
        for item in cast(list[Any], fetch_data):
            if isinstance(item, tuple):
                pair = cast(tuple[Any, ...], item)
                if len(pair) >= 2 and isinstance(pair[1], (bytes, bytearray)):
                    return bytes(pair[1])
        return None

    def _test_connection_sync(self) -> bool:
        conn = self._open_readonly_session()
        self._safe_logout(conn)
        return True

    def _list_messages_sync(self, since: datetime) -> list[EmailHeader]:
        since_utc = normalize_utc(since)
        imap_since = since_utc.strftime("%d-%b-%Y")
        conn = self._open_readonly_session()
        headers: list[EmailHeader] = []
        try:
            status, data = conn.uid("SEARCH", None, "SINCE", imap_since)
            if status != "OK" or not data or not data[0]:
                return []
            raw_uids = cast(bytes, data[0]).split()
            for uid in raw_uids:
                fetch_status, msg_data = conn.uid(
                    "FETCH",
                    uid,
                    "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM SUBJECT DATE)])",
                )
                if fetch_status != "OK":
                    continue
                raw_bytes = self._extract_raw_bytes(msg_data)
                if raw_bytes is None:
                    continue
                parsed = parse_rfc822_email_bytes(
                    raw_bytes,
                    fallback_message_id=f"uid-{uid.decode('ascii', errors='replace')}",
                )
                if parsed.received_at < since_utc:
                    continue
                self._uid_by_message_id[parsed.provider_message_id] = uid
                headers.append(
                    EmailHeader(
                        provider_message_id=parsed.provider_message_id,
                        sender=parsed.sender,
                        subject=parsed.subject,
                        received_at=parsed.received_at,
                    )
                )
        except imaplib.IMAP4.error as exc:
            if _is_auth_error(exc):
                raise EmailAuthExpiredError("IMAP session authentication expired.") from exc
            raise EmailProviderUnreachableError("IMAP search/fetch failed.") from exc
        except (OSError, TimeoutError, ssl.SSLError) as exc:
            raise EmailProviderUnreachableError("IMAP connection interrupted.") from exc
        finally:
            self._safe_logout(conn)

        headers.sort(key=lambda h: h.received_at)
        return headers

    def _get_snippet_sync(self, msg_id: str) -> EmailSnippet:
        cached = self._snippet_cache.get(msg_id)
        if cached is not None:
            return cached

        conn = self._open_readonly_session()
        try:
            uid = self._uid_by_message_id.get(msg_id)
            if uid is None:
                status, data = conn.uid("SEARCH", None, "HEADER", "Message-ID", msg_id)
                if status != "OK" or not data or not data[0]:
                    raise EmailProviderUnreachableError(
                        f"Message-ID '{msg_id}' not found in folder '{self._folder}'."
                    )
                uid = cast(bytes, data[0]).split()[0]

            fetch_status, msg_data = conn.uid("FETCH", uid, "(BODY.PEEK[])")
            if fetch_status != "OK":
                raise EmailProviderUnreachableError(f"Failed to peek message '{msg_id}'.")
            raw_bytes = self._extract_raw_bytes(msg_data)
            if raw_bytes is None:
                raise EmailProviderUnreachableError(f"Empty MIME payload for '{msg_id}'.")
            snippet = parse_rfc822_email_bytes(raw_bytes, fallback_message_id=msg_id)
            self._snippet_cache[msg_id] = snippet
            return snippet
        except EmailProviderUnreachableError:
            raise
        except EmailAuthExpiredError:
            raise
        except imaplib.IMAP4.error as exc:
            if _is_auth_error(exc):
                raise EmailAuthExpiredError("IMAP authentication expired.") from exc
            raise EmailProviderUnreachableError("IMAP fetch failed.") from exc
        except (OSError, TimeoutError, ssl.SSLError) as exc:
            raise EmailProviderUnreachableError("IMAP network error during fetch.") from exc
        finally:
            self._safe_logout(conn)

    async def test_connection(self) -> bool:
        """Verify TLS login and read-only folder selection (`SEC-004`)."""
        return await asyncio.to_thread(self._test_connection_sync)

    async def list_messages(self, since: datetime) -> list[EmailHeader]:
        """List read-only message headers received on or after `since`."""
        return await asyncio.to_thread(self._list_messages_sync, since)

    async def get_snippet(self, msg_id: str) -> EmailSnippet:
        """Peek full MIME message without mutating `\\Seen` flags and return <=400-char snippet."""
        return await asyncio.to_thread(self._get_snippet_sync, msg_id)
