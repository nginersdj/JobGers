"""Typed Python Protocols and immutable Pydantic DTOs for PORT-001..PORT-005."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field


class _FrozenDTO(BaseModel):
    model_config = ConfigDict(frozen=True)


# ---------------------------------------------------------------------------
# PORT-001: LLMProvider
# ---------------------------------------------------------------------------


class ProviderCapabilities(_FrozenDTO):
    """Declared model-agnostic LLM adapter capabilities (Tech PRD §12.2)."""

    max_context_tokens: int
    supports_json_schema: bool
    cost_per_1k_input_usd: float
    cost_per_1k_output_usd: float
    requests_per_minute: int


class StructuredResult(_FrozenDTO):
    """Validated structured LLM output plus token/cost accounting metadata."""

    provider: str
    model: str
    data: dict[str, Any]
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0


class LLMProvider(Protocol):
    """PORT-001 model-agnostic structured generation contract."""

    @property
    def capabilities(self) -> ProviderCapabilities: ...

    async def generate_structured(
        self,
        task: str,
        schema: Mapping[str, Any],
        input_data: Mapping[str, Any],
        model_override: str | None = None,
    ) -> StructuredResult: ...


# ---------------------------------------------------------------------------
# PORT-002: JobSource
# ---------------------------------------------------------------------------


class JobSearchPrefs(_FrozenDTO):
    """Candidate preferences passed to job-source adapters."""

    target_titles: tuple[str, ...]
    preferred_locations: tuple[str, ...] = ()
    remote_india: bool = True
    experience_level: str | None = None
    exclusions: tuple[str, ...] = ()
    limit: int = 30


class RawJob(_FrozenDTO):
    """Normalized raw job listing returned by a PORT-002 adapter."""

    title: str
    company: str
    location_india: str
    job_url: str
    source_type: str
    description_text: str | None = None
    salary_inr_min: int | None = None
    salary_inr_max: int | None = None
    posted_at: datetime | None = None


class JobSource(Protocol):
    """PORT-002 job discovery connector contract."""

    async def validate(self, config: Mapping[str, Any]) -> bool: ...

    async def search(self, prefs: JobSearchPrefs) -> list[RawJob]: ...

    async def read_description(self, url: str) -> str: ...


# ---------------------------------------------------------------------------
# PORT-003: EmailReader (Read-Only, SEC-004)
# ---------------------------------------------------------------------------


class EmailHeader(_FrozenDTO):
    """Read-only email message header metadata."""

    provider_message_id: str
    sender: str
    subject: str
    received_at: datetime


class EmailSnippet(_FrozenDTO):
    """Minimized read-only email snippet (≤400 chars)."""

    provider_message_id: str
    sender: str
    subject: str
    received_at: datetime
    snippet: str = Field(max_length=400)


class EmailReader(Protocol):
    """PORT-003 strictly read-only mailbox contract (SEC-004)."""

    async def test_connection(self) -> bool: ...

    async def list_messages(self, since: datetime) -> list[EmailHeader]: ...

    async def get_snippet(self, msg_id: str) -> EmailSnippet: ...


# ---------------------------------------------------------------------------
# PORT-004: DocumentRenderer
# ---------------------------------------------------------------------------


class DocumentRenderer(Protocol):
    """PORT-004 LaTeX `.tex` and `.pdf` rendering contract (ADR-008)."""

    async def render_pdf(self, tex_source: str) -> bytes: ...

    def render_tex(self, template: str, ctx: Mapping[str, Any]) -> str: ...


# ---------------------------------------------------------------------------
# PORT-005: ContactFinder (Next Slice)
# ---------------------------------------------------------------------------


class PublicContact(_FrozenDTO):
    """Public hiring manager contact result (FR-010)."""

    name: str
    title: str
    profile_url: str


class ContactFinder(Protocol):
    """PORT-005 public hiring manager discovery contract."""

    async def find_hiring_managers(
        self,
        company: str,
        role: str,
        location: str,
    ) -> list[PublicContact]: ...
