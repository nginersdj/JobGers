"""Port interfaces for SVC-007 outreach-service."""

from __future__ import annotations

from services.outreach.ports.clients import (
    LLMProvider,
    ProfileClient,
    PromptBundle,
    ProviderCapabilities,
    StructuredResult,
    TrackerClient,
    load_prompt_bundle,
)
from services.outreach.ports.contact_finder import ContactFinder, PublicContact
from services.outreach.ports.repository import OutreachRepository

__all__ = [
    "ContactFinder",
    "LLMProvider",
    "OutreachRepository",
    "ProfileClient",
    "PromptBundle",
    "ProviderCapabilities",
    "PublicContact",
    "StructuredResult",
    "TrackerClient",
    "load_prompt_bundle",
]
