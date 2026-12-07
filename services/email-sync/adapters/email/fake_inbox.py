"""Deterministic in-memory / `.eml` fixture read-only inbox (`PORT-003` test double)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from services.email_sync.adapters.email.imap_adapter import parse_rfc822_email_bytes
from services.email_sync.domain.entities import (
    MAX_SNIPPET_LENGTH,
    normalize_utc,
    truncate_snippet,
)
from services.email_sync.ports.email_reader import (
    EmailAuthExpiredError,
    EmailHeader,
    EmailProviderUnreachableError,
    EmailSnippet,
)


class FakeReadOnlyInbox:
    """Strictly read-only `EmailReader` test double backed by snippets or `.eml` fixtures."""

    def __init__(
        self,
        snippets: Sequence[EmailSnippet] | None = None,
        *,
        simulate_auth_expired: bool = False,
        simulate_unreachable: bool = False,
    ) -> None:
        self._snippets: dict[str, EmailSnippet] = {}
        self.simulate_auth_expired = simulate_auth_expired
        self.simulate_unreachable = simulate_unreachable
        for item in snippets or ():
            self.add_snippet(item)

    @classmethod
    def from_eml_directory(
        cls,
        directory: Path,
        *,
        simulate_auth_expired: bool = False,
        simulate_unreachable: bool = False,
    ) -> FakeReadOnlyInbox:
        """Load all `*.eml` files in `directory` sorted by filename."""
        inbox = cls(
            simulate_auth_expired=simulate_auth_expired,
            simulate_unreachable=simulate_unreachable,
        )
        if directory.is_dir():
            for path in sorted(directory.glob("*.eml")):
                inbox.add_eml_file(path)
        return inbox

    def add_snippet(self, snippet: EmailSnippet) -> None:
        """Register an `EmailSnippet` enforcing `<=400`-char minimization."""
        minimized = EmailSnippet(
            provider_message_id=snippet.provider_message_id,
            sender=snippet.sender,
            subject=snippet.subject,
            received_at=normalize_utc(snippet.received_at),
            snippet=truncate_snippet(snippet.snippet, MAX_SNIPPET_LENGTH),
        )
        self._snippets[minimized.provider_message_id] = minimized

    def add_eml_bytes(self, raw_bytes: bytes) -> EmailSnippet:
        """Parse raw `.eml` bytes and register the minimized snippet."""
        snippet = parse_rfc822_email_bytes(raw_bytes)
        self.add_snippet(snippet)
        return snippet

    def add_eml_file(self, path: Path) -> EmailSnippet:
        """Read and parse a `.eml` fixture file into the fake inbox."""
        return self.add_eml_bytes(path.read_bytes())

    def _check_health_flags(self) -> None:
        if self.simulate_auth_expired:
            raise EmailAuthExpiredError("Simulated read-only email authentication expiry.")
        if self.simulate_unreachable:
            raise EmailProviderUnreachableError("Simulated read-only email provider outage.")

    async def test_connection(self) -> bool:
        """Simulate read-only connection check."""
        self._check_health_flags()
        return True

    async def list_messages(self, since: datetime) -> list[EmailHeader]:
        """Return headers for messages received on or after `since`."""
        self._check_health_flags()
        since_utc = normalize_utc(since)
        headers = [
            EmailHeader(
                provider_message_id=item.provider_message_id,
                sender=item.sender,
                subject=item.subject,
                received_at=item.received_at,
            )
            for item in self._snippets.values()
            if item.received_at >= since_utc
        ]
        headers.sort(key=lambda h: h.received_at)
        return headers

    async def get_snippet(self, msg_id: str) -> EmailSnippet:
        """Return the minimized `<=400`-char snippet for `msg_id`."""
        self._check_health_flags()
        snippet = self._snippets.get(msg_id)
        if snippet is None:
            raise EmailProviderUnreachableError(
                f"Message '{msg_id}' not found in FakeReadOnlyInbox."
            )
        return snippet
