"""PORT-003 EmailReader protocol re-export and typed read-only exceptions (SEC-004)."""

from __future__ import annotations

from contracts.ports.protocols import EmailHeader, EmailReader, EmailSnippet


class EmailAuthExpiredError(Exception):
    """Raised when IMAP or Gmail OAuth credentials are expired, invalid, or revoked."""


class EmailProviderUnreachableError(Exception):
    """Raised when the read-only email provider cannot be reached or returns transient errors."""


__all__ = [
    "EmailAuthExpiredError",
    "EmailHeader",
    "EmailProviderUnreachableError",
    "EmailReader",
    "EmailSnippet",
]
