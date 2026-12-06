"""Typed port protocols and immutable DTOs for Jobgers ports (PORT-001..PORT-005)."""

from contracts.ports.protocols import (
    ContactFinder,
    DocumentRenderer,
    EmailHeader,
    EmailReader,
    EmailSnippet,
    JobSearchPrefs,
    JobSource,
    LLMProvider,
    ProviderCapabilities,
    PublicContact,
    RawJob,
    StructuredResult,
)

__all__ = [
    "ContactFinder",
    "DocumentRenderer",
    "EmailHeader",
    "EmailReader",
    "EmailSnippet",
    "JobSearchPrefs",
    "JobSource",
    "LLMProvider",
    "ProviderCapabilities",
    "PublicContact",
    "RawJob",
    "StructuredResult",
]
