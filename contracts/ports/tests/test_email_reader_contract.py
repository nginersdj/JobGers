"""Reusable PORT-003 (`EmailReader`) contract & read-only enforcement suite (PH-10, SEC-004)."""

from __future__ import annotations

import base64
import imaplib
import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from jobgers_shared.core_ports import DictSecretStore
from jobgers_shared.logging import configure_logging
from pydantic import ValidationError
from services.email_sync.adapters.email.fake_inbox import FakeReadOnlyInbox
from services.email_sync.adapters.email.gmail_oauth_adapter import (
    GMAIL_READONLY_SCOPE,
    REQUIRED_SCOPES,
    GmailOAuthAdapter,
)
from services.email_sync.adapters.email.imap_adapter import (
    ImapReadOnlyAdapter,
    parse_rfc822_email_bytes,
)
from services.email_sync.ports.email_reader import (
    EmailAuthExpiredError,
    EmailProviderUnreachableError,
)

from contracts.ports.protocols import EmailHeader, EmailReader, EmailSnippet

EML_FIXTURES_DIR = (
    Path(__file__).resolve().parents[3] / "services" / "email-sync" / "tests" / "fixtures" / "eml"
)

_FORBIDDEN_WRITE_METHODS: tuple[str, ...] = (
    "send",
    "send_message",
    "reply",
    "forward",
    "delete",
    "delete_message",
    "expunge",
    "append",
    "store",
    "mark_read",
    "modify",
    "trash",
    "insert",
    "draft",
    "create_draft",
)

_SECRET_APP_PASSWORD = "imap-app-password-super-secret-999"
_SECRET_OAUTH_REFRESH = "oauth-refresh-secret-token-999"
_SECRET_OAUTH_CLIENT = "oauth-client-secret-999"
_SECRET_ACCESS_TOKEN = "oauth-access-token-secret-999"

_FIXTURE_FILENAMES: tuple[str, ...] = (
    "acme_interview.eml",
    "zepto_ambiguous.eml",
    "promo_newsletter.eml",
    "mime_encoded_offer.eml",
)


def _load_fixture_bytes() -> dict[str, bytes]:
    return {name: (EML_FIXTURES_DIR / name).read_bytes() for name in _FIXTURE_FILENAMES}


class _FakeImap4Ssl:
    """In-process fake `imaplib.IMAP4_SSL` capturing read-only `select()` and `BODY.PEEK` calls."""

    def __init__(
        self,
        messages_by_uid: dict[bytes, bytes],
        *,
        fail_auth: bool = False,
        fail_select: bool = False,
        expected_folder: str | None = None,
    ) -> None:
        self._messages = messages_by_uid
        self._fail_auth = fail_auth
        self._fail_select = fail_select
        self._expected_folder = expected_folder
        self.login_calls: list[tuple[str, str]] = []
        self.select_calls: list[tuple[str, bool]] = []
        self.uid_commands: list[tuple[str, tuple[Any, ...]]] = []
        self.logged_out: bool = False

    def login(self, user: str, password: str) -> tuple[str, list[bytes]]:
        self.login_calls.append((user, password))
        if self._fail_auth:
            raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials")
        return "OK", [b"Logged in"]

    def select(self, mailbox: str = "INBOX", readonly: bool = False) -> tuple[str, list[bytes]]:
        self.select_calls.append((mailbox, readonly))
        if self._fail_select:
            return "NO", [b"Mailbox does not exist"]
        if self._expected_folder is not None and mailbox != self._expected_folder:
            return "NO", [b"Unexpected mailbox"]
        return "OK", [str(len(self._messages)).encode("ascii")]

    def uid(self, command: str, *args: Any) -> tuple[str, list[Any]]:
        self.uid_commands.append((command, args))
        cmd_upper = command.upper()
        if cmd_upper == "SEARCH":
            if len(args) >= 4 and str(args[1]).upper() == "HEADER":
                target_mid = str(args[3])
                matched = [
                    uid for uid, raw in self._messages.items() if target_mid.encode("utf-8") in raw
                ]
                return "OK", [b" ".join(matched)]
            return "OK", [b" ".join(self._messages.keys())]

        if cmd_upper == "FETCH":
            uid = cast(bytes, args[0])
            spec = str(args[1])
            raw = self._messages.get(uid)
            if raw is None:
                return "NO", []
            if "HEADER.FIELDS" in spec:
                header_block = raw.split(b"\n\n", 1)[0] + b"\r\n\r\n"
                return "OK", [(b"1 (BODY[HEADER.FIELDS] {100}", header_block), b")"]
            return "OK", [(b"1 (BODY[] {500}", raw), b")"]

        raise AssertionError(f"Unexpected IMAP command: {command}")

    def logout(self) -> tuple[str, list[bytes]]:
        self.logged_out = True
        return "BYE", [b"Logging out"]


def _build_imap_fixture_adapter(
    *,
    folder: str = "INBOX",
    captured_clients: list[_FakeImap4Ssl] | None = None,
    fail_auth: bool = False,
    connect_error: Exception | None = None,
) -> ImapReadOnlyAdapter:
    fixtures = _load_fixture_bytes()
    by_uid = {
        f"{idx + 101}".encode("ascii"): fixtures[name]
        for idx, name in enumerate(_FIXTURE_FILENAMES)
    }

    def _factory(_host: str, _port: int) -> _FakeImap4Ssl:
        if connect_error is not None:
            raise connect_error
        client = _FakeImap4Ssl(
            by_uid,
            fail_auth=fail_auth,
            expected_folder=folder,
        )
        if captured_clients is not None:
            captured_clients.append(client)
        return client

    return ImapReadOnlyAdapter(
        secret_store=DictSecretStore(
            {
                "EMAIL_IMAP_HOST": "imap.gmail.com",
                "EMAIL_IMAP_USERNAME": "candidate@gmail.com",
                "EMAIL_IMAP_APP_PASSWORD": _SECRET_APP_PASSWORD,
            }
        ),
        folder=folder,
        imap_factory=_factory,
    )


def _build_gmail_fixture_adapter(
    *,
    recorded_requests: list[httpx.Request] | None = None,
    token_scope: str = GMAIL_READONLY_SCOPE,
    api_status_override: int | None = None,
) -> GmailOAuthAdapter:
    fixtures = _load_fixture_bytes()
    gmail_records: dict[str, dict[str, Any]] = {}
    for idx, name in enumerate(_FIXTURE_FILENAMES):
        raw_bytes = fixtures[name]
        parsed = parse_rfc822_email_bytes(raw_bytes)
        gid = f"gmail-{idx + 1}"
        b64_raw = base64.urlsafe_b64encode(raw_bytes).decode("ascii").rstrip("=")
        gmail_records[gid] = {
            "id": gid,
            "raw": b64_raw,
            "snippet": parsed.snippet,
            "payload": {
                "headers": [
                    {"name": "Message-ID", "value": parsed.provider_message_id},
                    {"name": "From", "value": parsed.sender},
                    {"name": "Subject", "value": parsed.subject},
                    {
                        "name": "Date",
                        "value": parsed.received_at.strftime("%a, %d %b %Y %H:%M:%S +0000"),
                    },
                ]
            },
        }

    def _handler(request: httpx.Request) -> httpx.Response:
        if recorded_requests is not None:
            recorded_requests.append(request)

        if str(request.url) == "https://oauth2.googleapis.com/token":
            return httpx.Response(
                200,
                json={
                    "access_token": _SECRET_ACCESS_TOKEN,
                    "token_type": "Bearer",
                    "expires_in": 3600,
                    "scope": token_scope,
                },
            )

        if api_status_override is not None:
            return httpx.Response(api_status_override, json={"error": "simulated failure"})

        path = request.url.path
        if path.endswith("/profile"):
            return httpx.Response(200, json={"emailAddress": "candidate@gmail.com"})

        if path.endswith("/messages"):
            return httpx.Response(
                200,
                json={"messages": [{"id": gid} for gid in gmail_records]},
            )

        if "/messages/" in path:
            gid = path.rsplit("/", 1)[-1]
            rec = gmail_records.get(gid)
            if rec is None:
                return httpx.Response(404, json={"error": "Not found"})
            if request.url.params.get("format") == "raw":
                return httpx.Response(200, json={"id": gid, "raw": rec["raw"]})
            return httpx.Response(200, json=rec)

        return httpx.Response(404, json={"error": f"Unhandled path {path}"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
    return GmailOAuthAdapter(
        secret_store=DictSecretStore(
            {
                "EMAIL_GMAIL_CLIENT_ID": "client-123",
                "EMAIL_GMAIL_CLIENT_SECRET": _SECRET_OAUTH_CLIENT,
                "EMAIL_GMAIL_REFRESH_TOKEN": _SECRET_OAUTH_REFRESH,
            }
        ),
        client=client,
    )


# ---------------------------------------------------------------------------
# PORT-003 Shared Contract Suite (FakeReadOnlyInbox, ImapReadOnlyAdapter, GmailOAuthAdapter)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("adapter_kind", ["fake", "imap", "gmail_oauth"])
async def test_SEC004_NFR007_port003_readonly_contract_and_zero_write_methods(
    adapter_kind: str,
) -> None:
    """PORT-003, SEC-004, NFR-007: EmailReader adapters are read-only and decode EML fixtures."""
    adapter: EmailReader
    if adapter_kind == "fake":
        adapter = FakeReadOnlyInbox.from_eml_directory(EML_FIXTURES_DIR)
    elif adapter_kind == "imap":
        adapter = _build_imap_fixture_adapter()
    else:
        adapter = _build_gmail_fixture_adapter()

    for forbidden in _FORBIDDEN_WRITE_METHODS:
        assert not hasattr(adapter, forbidden), (
            f"{type(adapter).__name__} must not expose write method '{forbidden}'"
        )

    assert await adapter.test_connection() is True

    since = datetime(2026, 4, 1, 0, 0, 0, tzinfo=UTC)
    headers = await adapter.list_messages(since)
    assert len(headers) == len(_FIXTURE_FILENAMES)
    for hdr in headers:
        assert isinstance(hdr, EmailHeader)
        assert hdr.provider_message_id.strip() != ""
        assert hdr.sender.strip() != ""
        assert hdr.subject.strip() != ""
        assert hdr.received_at.tzinfo is not None

    # Verify RFC 2047 MIME decoded Offer email + <=400-char snippet cap
    offer_hdr = next(h for h in headers if "mime-offer-001" in h.provider_message_id)
    assert "Razorpay Recruiting" in offer_hdr.sender
    assert "Offer Letter: Razorpay" in offer_hdr.subject
    assert "₹45L" in offer_hdr.subject

    offer_snippet = await adapter.get_snippet(offer_hdr.provider_message_id)
    assert isinstance(offer_snippet, EmailSnippet)
    assert len(offer_snippet.snippet) <= 400
    assert "Staff Engineer" in offer_snippet.snippet

    # Verify future `since` filters out older messages
    future_headers = await adapter.list_messages(datetime(2026, 5, 1, 0, 0, 0, tzinfo=UTC))
    assert future_headers == []


async def test_SEC004_NFR007_imap_adapter_enforces_readonly_true_and_configurable_folder() -> None:
    """SEC-004, RISK-T05, SEC-002: ImapReadOnlyAdapter enforces readonly=True and IMAP_FOLDER."""
    captured: list[_FakeImap4Ssl] = []
    adapter = _build_imap_fixture_adapter(
        folder="[Gmail]/All Mail",
        captured_clients=captured,
    )

    assert await adapter.test_connection() is True
    headers = await adapter.list_messages(datetime(2026, 4, 1, 0, 0, 0, tzinfo=UTC))
    assert len(headers) == len(_FIXTURE_FILENAMES)
    snippet = await adapter.get_snippet(headers[0].provider_message_id)
    assert len(snippet.snippet) <= 400

    assert len(captured) >= 2
    for client in captured:
        assert client.logged_out is True
        assert client.select_calls, "IMAP select() must be called"
        for mailbox, readonly in client.select_calls:
            assert mailbox == "[Gmail]/All Mail"
            assert readonly is True, "SEC-004 violation: IMAP folder must open with readonly=True"
        for cmd, args in client.uid_commands:
            if cmd.upper() == "FETCH":
                assert "BODY.PEEK" in str(args[1]).upper()

    # Auth failure raises EmailAuthExpiredError without leaking password in logs or exception
    log_stream = io.StringIO()
    configure_logging("imap-test", stream=log_stream)
    bad_auth = _build_imap_fixture_adapter(fail_auth=True)
    with pytest.raises(EmailAuthExpiredError) as auth_exc:
        await bad_auth.test_connection()
    assert _SECRET_APP_PASSWORD not in str(auth_exc.value)
    assert _SECRET_APP_PASSWORD not in log_stream.getvalue()

    # Connection timeout raises EmailProviderUnreachableError
    unreachable = _build_imap_fixture_adapter(connect_error=TimeoutError("Timed out"))
    with pytest.raises(EmailProviderUnreachableError):
        await unreachable.test_connection()


async def test_SEC004_NFR007_gmail_oauth_enforces_readonly_scope_and_get_only() -> None:
    """SEC-004, NFR-007, SEC-002: GmailOAuthAdapter requests gmail.readonly and issues GETs only."""
    assert GmailOAuthAdapter.readonly_scope == GMAIL_READONLY_SCOPE
    assert REQUIRED_SCOPES == (GMAIL_READONLY_SCOPE,)

    recorded: list[httpx.Request] = []
    adapter = _build_gmail_fixture_adapter(recorded_requests=recorded)
    assert await adapter.test_connection() is True

    headers = await adapter.list_messages(datetime(2026, 4, 1, 0, 0, 0, tzinfo=UTC))
    assert len(headers) == len(_FIXTURE_FILENAMES)
    snippet = await adapter.get_snippet(headers[-1].provider_message_id)
    assert len(snippet.snippet) <= 400

    token_requests = [r for r in recorded if str(r.url) == "https://oauth2.googleapis.com/token"]
    assert len(token_requests) == 1
    token_form = token_requests[0].content.decode("utf-8")
    assert "gmail.readonly" in token_form
    assert "gmail.send" not in token_form
    assert "gmail.modify" not in token_form

    gmail_api_requests = [r for r in recorded if "gmail.googleapis.com" in str(r.url)]
    assert gmail_api_requests
    for req in gmail_api_requests:
        assert req.method == "GET", f"SEC-004 violation: non-GET Gmail API call {req.method}"

    # Reject token response missing gmail.readonly scope (e.g., wrong scope returned)
    bad_scope_adapter = _build_gmail_fixture_adapter(
        token_scope="https://www.googleapis.com/auth/gmail.send"
    )
    with pytest.raises(EmailAuthExpiredError):
        await bad_scope_adapter.test_connection()

    # 401 -> EmailAuthExpiredError; 503 -> EmailProviderUnreachableError; zero token leaks
    log_stream = io.StringIO()
    configure_logging("gmail-test", stream=log_stream)
    expired_adapter = _build_gmail_fixture_adapter(api_status_override=401)
    with pytest.raises(EmailAuthExpiredError) as exc_401:
        await expired_adapter.test_connection()
    assert _SECRET_OAUTH_REFRESH not in str(exc_401.value)
    assert _SECRET_ACCESS_TOKEN not in str(exc_401.value)
    assert _SECRET_OAUTH_REFRESH not in log_stream.getvalue()
    assert _SECRET_ACCESS_TOKEN not in log_stream.getvalue()

    outage_adapter = _build_gmail_fixture_adapter(api_status_override=503)
    with pytest.raises(EmailProviderUnreachableError):
        await outage_adapter.test_connection()


async def test_SEC004_NFR007_fake_readonly_inbox_failure_modes_and_snippet_cap() -> None:
    """PORT-003: EmailSnippet enforces <=400 chars and FakeReadOnlyInbox caps raw EML bodies."""
    with pytest.raises(ValidationError):
        EmailSnippet(
            provider_message_id="<too-long@example.com>",
            sender="recruiting@example.com",
            subject="Overlength snippet",
            received_at=datetime(2026, 4, 20, 10, 0, 0, tzinfo=UTC),
            snippet="a " * 250,
        )

    long_body = ("word " * 120).strip()
    assert len(long_body) > 400
    raw_eml = (
        "From: recruiting@example.com\r\n"
        "To: candidate@example.com\r\n"
        "Subject: Long body test\r\n"
        "Date: Mon, 20 Apr 2026 10:00:00 +0000\r\n"
        "Message-ID: <long-msg@example.com>\r\n"
        "MIME-Version: 1.0\r\n"
        'Content-Type: text/plain; charset="utf-8"\r\n'
        "\r\n"
        f"{long_body}\r\n"
    ).encode()

    inbox = FakeReadOnlyInbox()
    added = inbox.add_eml_bytes(raw_eml)
    assert len(added.snippet) <= 400
    assert added.snippet.endswith("...")

    fetched = await inbox.get_snippet("<long-msg@example.com>")
    assert len(fetched.snippet) <= 400

    inbox.simulate_auth_expired = True
    with pytest.raises(EmailAuthExpiredError):
        await inbox.list_messages(datetime(2026, 4, 1, 0, 0, 0, tzinfo=UTC))

    inbox.simulate_auth_expired = False
    inbox.simulate_unreachable = True
    with pytest.raises(EmailProviderUnreachableError):
        await inbox.test_connection()

    # Verify JSON-serializable header fields match expected UTC normalization
    inbox.simulate_unreachable = False
    headers = await inbox.list_messages(fetched.received_at - timedelta(minutes=1))
    assert (
        json.loads(headers[0].model_dump_json())["provider_message_id"] == "<long-msg@example.com>"
    )
